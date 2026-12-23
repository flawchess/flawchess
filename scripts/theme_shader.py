"""Render the pictures of the light app themes with a GLSL fragment shader on the graphics card.

Path tracing (soft shadows, bounced light, refraction in ice) takes hours in numpy and seconds on a
GPU. Chrome is on every developer machine and brings WebGL2, so there is no new dependency: this
module serves one page, headless Chrome renders it, and the page posts back linear float pixels.

A shader defines `vec4 render(vec2 px)`: linear color with premultiplied alpha at pixel `px` (origin
in the lower left corner). It is called once per sample with `rnd()` freshly seeded, and the mean is
returned. The image is drawn in tiles, because the driver kills a draw call that takes seconds.
"""

from __future__ import annotations

import http.server
import json
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import numpy as np

CHROME_NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chrome")
RENDER_TIMEOUT_S = 1500
TILE_PX = 128

SHADER_DIR = Path(__file__).resolve().parent / "theme_shaders"

_HEAD = """#version 300 es
precision highp float;
precision highp int;
precision highp sampler2D;
uniform vec2 iResolution;
uniform int iSample;
uniform int iSamples;
uniform sampler2D iTex0;
uniform sampler2D iTex1;
uniform sampler2D iTex2;
uniform sampler2D iTex3;
out vec4 outColor;
uint rndState;
float rnd() {
  rndState = rndState * 747796405u + 2891336453u;
  uint w = ((rndState >> ((rndState >> 28u) + 4u)) ^ rndState) * 277803737u;
  return float((w >> 22u) ^ w) / 4294967296.0;
}
"""

_TAIL = """
void main() {
  uvec2 p = uvec2(gl_FragCoord.xy);
  rndState = p.x * 1973u + p.y * 9277u * 65537u + uint(iSample) * 26699u + 911u;
  rnd(); rnd();
  vec4 c = render(gl_FragCoord.xy - 0.5 + vec2(rnd(), rnd()));
  if (any(isnan(c)) || any(isinf(c))) c = vec4(0);
  outColor = c;
}
"""

_PAGE = """<!doctype html><canvas id=c></canvas><script>
(async () => {
  const say = (t) => fetch('/log', { method: 'POST', body: t });
  try {
    const job = await (await fetch('/job')).json();
    const gl = document.getElementById('c').getContext('webgl2', { powerPreference: 'high-performance' });
    if (!gl) throw new Error('no WebGL2');
    if (!gl.getExtension('EXT_color_buffer_float')) throw new Error('no float targets');
    gl.getExtension('EXT_float_blend');
    gl.getExtension('OES_texture_float_linear');
    const make = (type, src) => {
      const s = gl.createShader(type);
      gl.shaderSource(s, src);
      gl.compileShader(s);
      if (!gl.getShaderParameter(s, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(s));
      return s;
    };
    const prog = gl.createProgram();
    gl.attachShader(prog, make(gl.VERTEX_SHADER, '#version 300 es\\nvoid main(){vec2 p=vec2((gl_VertexID<<1)&2,gl_VertexID&2);gl_Position=vec4(p*2.-1.,0,1);}'));
    gl.attachShader(prog, make(gl.FRAGMENT_SHADER, job.source));
    gl.linkProgram(prog);
    if (!gl.getProgramParameter(prog, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(prog));
    gl.useProgram(prog);
    const { width: w, height: h, samples, tile } = job;
    const texture = (unit, tw, th, data) => {
      const t = gl.createTexture();
      gl.activeTexture(gl.TEXTURE0 + unit);
      gl.bindTexture(gl.TEXTURE_2D, t);
      gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA32F, tw, th, 0, gl.RGBA, gl.FLOAT, data);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
      gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MAG_FILTER, gl.LINEAR);
      return t;
    };
    for (const [i, [th, tw]] of job.textures.entries()) {
      const raw = new Float32Array(await (await fetch('/tex/' + i)).arrayBuffer());
      texture(i, tw, th, raw);
      gl.uniform1i(gl.getUniformLocation(prog, 'iTex' + i), i);
    }
    const target = texture(7, w, h, null);
    gl.activeTexture(gl.TEXTURE7);
    gl.bindFramebuffer(gl.FRAMEBUFFER, gl.createFramebuffer());
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, target, 0);
    gl.bindTexture(gl.TEXTURE_2D, null);
    gl.viewport(0, 0, w, h);
    gl.clearColor(0, 0, 0, 0);
    gl.clear(gl.COLOR_BUFFER_BIT);
    gl.bindVertexArray(gl.createVertexArray());
    gl.enable(gl.BLEND);
    gl.blendFunc(gl.ONE, gl.ONE);
    gl.enable(gl.SCISSOR_TEST);
    gl.uniform2f(gl.getUniformLocation(prog, 'iResolution'), w, h);
    gl.uniform1i(gl.getUniformLocation(prog, 'iSamples'), samples);
    const uSample = gl.getUniformLocation(prog, 'iSample');
    const one = new Float32Array(4);
    for (let s = 0; s < samples; s++) {
      gl.uniform1i(uSample, s);
      for (let y = 0; y < h; y += tile)
        for (let x = 0; x < w; x += tile) {
          gl.scissor(x, y, tile, tile);
          gl.drawArrays(gl.TRIANGLES, 0, 3);
          if (((x / tile) & 3) === 3) gl.readPixels(0, 0, 1, 1, gl.RGBA, gl.FLOAT, one);
        }
      if (gl.isContextLost()) throw new Error('context lost');
      if (s % 32 === 0) await new Promise((r) => setTimeout(r));
    }
    const out = new Float32Array(w * h * 4);
    gl.readPixels(0, 0, w, h, gl.RGBA, gl.FLOAT, out);
    await fetch('/result', { method: 'POST', body: out.buffer });
  } catch (e) {
    await say(String(e.stack || e));
  }
})();
</script>"""


def tonemap(light: np.ndarray, exposure: float = 0.5, saturation: float = 1.18) -> np.ndarray:
    """Linear light to display color, with a soft shoulder instead of blown-out snow and sand."""
    x = np.maximum(light * exposure, 0)
    color = np.clip(x * (1 + x / 9) / (1 + x * 0.42), 0, 1) ** (1 / 2.2)
    grey = color.mean(axis=-1, keepdims=True)
    return np.clip(grey + (color - grey) * saturation, 0, 1)


def picture(pixels: np.ndarray, exposure: float = 0.5) -> tuple[np.ndarray, np.ndarray]:
    """What render() returned, as display color and straight alpha."""
    alpha = pixels[..., 3]
    return tonemap(pixels[..., :3] / np.maximum(alpha, 1e-3)[..., None], exposure), alpha


def _nvidia_env() -> dict[str, str]:
    """On a laptop with two graphics cards, asks for the NVIDIA one. Harmless without it."""
    vendor = Path("/usr/share/glvnd/egl_vendor.d/10_nvidia.json")
    if not vendor.exists():
        return {}
    return {
        "__NV_PRIME_RENDER_OFFLOAD": "1",
        "__GLX_VENDOR_LIBRARY_NAME": "nvidia",
        "__EGL_VENDOR_LIBRARY_FILENAMES": str(vendor),
    }


def chrome_path() -> str:
    chrome = next((path for name in CHROME_NAMES if (path := shutil.which(name))), None)
    if chrome is None:
        raise RuntimeError("Chrome or Chromium is needed to render the theme pictures")
    return chrome


def shader(name: str) -> str:
    """A shader file from scripts/theme_shaders, with its `#include "x"` lines filled in."""
    lines = (SHADER_DIR / name).read_text().splitlines()
    return "\n".join(
        shader(line.split('"')[1]) if line.startswith("#include") else line for line in lines
    )


def render(
    source: str, width: int, height: int, samples: int, textures: list[np.ndarray] | None = None
) -> np.ndarray:
    """The mean of `samples` shader passes: height x width x 4, linear, row 0 at the top."""
    job = {
        "source": _HEAD + source + _TAIL,
        "width": width,
        "height": height,
        "samples": samples,
        "tile": TILE_PX,
        "textures": [t.shape[:2] for t in textures or []],
    }
    result: dict[str, bytes] = {}
    done = threading.Event()

    class Handler(http.server.BaseHTTPRequestHandler):
        def _send(self, body: bytes, kind: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self) -> None:
            if self.path == "/job":
                self._send(json.dumps(job).encode(), "application/json")
            elif self.path.startswith("/tex/"):
                # GL rows run upward.
                texture = (textures or [])[int(self.path[5:])][::-1]
                self._send(texture.astype(np.float32).tobytes(), "application/octet-stream")
            else:
                self._send(_PAGE.encode(), "text/html")

        def do_POST(self) -> None:
            body = self.rfile.read(int(self.headers["Content-Length"]))
            result[self.path] = body
            self._send(b"", "text/plain")
            done.set()

        def log_message(self, format: str, *args: object) -> None:
            pass

    chrome = chrome_path()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    with tempfile.TemporaryDirectory() as profile:
        browser = subprocess.Popen(
            [
                chrome,
                "--headless=new",
                "--no-first-run",
                "--ignore-gpu-blocklist",
                "--enable-gpu",
                "--use-angle=gl",
                "--disable-gpu-watchdog",
                f"--user-data-dir={profile}",
                f"http://127.0.0.1:{server.server_port}/",
            ],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env={**os.environ, **_nvidia_env()},
        )
        try:
            finished = done.wait(RENDER_TIMEOUT_S)
        finally:
            browser.terminate()
            browser.wait()
            server.shutdown()
    if not finished or "/result" not in result:
        raise RuntimeError(f"render failed: {result.get('/log', b'timeout').decode()[:4000]}")
    pixels = np.frombuffer(result["/result"], np.float32).reshape(height, width, 4)
    return pixels[::-1].astype(float) / samples
