"""Synthesize the two Sparring sounds in `frontend/public/sound/`.

- `Belt.mp3`, a koto, when a new belt is claimed: a run up the strings (D, E, G, A, B, ...), then an open
  fifth with a pressed string that bends up to D.
- `Sparring.mp3`, a shakuhachi (bamboo flute), on Start on the Sparring card: a slide into A, a turn, and a
  long high D with breath and vibrato.

No samples, so the clips are CC0 like the Walnut set. As loud as `WinChime.mp3`. The noise in them starts from
the state of the takes the owner picked: other noise gives the strings another timbre.

Needs ffmpeg. Run: uv run python scripts/gen_sparring_sounds.py
"""

from __future__ import annotations

import re
import subprocess
import tempfile
import wave
from pathlib import Path

import numpy as np

SAMPLE_RATE = 44_100
SOUND_DIR = Path(__file__).resolve().parents[1] / "frontend/public/sound"
KOTO_SECONDS = 3.4
SHAKUHACHI_SECONDS = 3.6
MAX_PEAK_DB = -1.5
# D, E, G, A, B over two octaves; the last chord is D, A and a C that is pressed up to D.
RUN_HZ = (293.7, 329.6, 392.0, 440.0, 493.9, 587.3, 659.3, 784.0, 880.0)
CHORD_HZ = ((293.7, 0.8), (440.0, 0.7))
PRESSED_HZ, PRESSED_GAIN, PRESSED_CENTS = 523.3, 0.95, 200
# The flute's line as (seconds, Hz, loudness). It glides between the points, as the player's head tilts.
FLUTE_LINE = (
    (0.0, 392.0, 0.0),
    (0.06, 415.0, 0.55),
    (0.20, 440.0, 0.9),
    (0.62, 440.0, 0.75),
    (0.68, 523.0, 0.8),
    (0.80, 523.0, 0.75),
    (0.86, 440.0, 0.75),
    (1.04, 440.0, 0.6),
    (1.10, 494.0, 0.35),
    (1.18, 560.0, 0.75),
    (1.34, 587.3, 1.0),
    (2.4, 587.3, 0.85),
    (3.0, 584.0, 0.35),
    (3.4, 570.0, 0.0),
    (SHAKUHACHI_SECONDS, 570.0, 0.0),
)
# States of PCG64 at the start of the picked takes.
KOTO_STATE = (141482056287868249256133432865037344312, 246372748743191663941368593957308174749)
SHAKUHACHI_STATE = (90800451668811580994809959668663680764, 246372748743191663941368593957308174749)


def _rng(state: tuple[int, int]) -> np.random.Generator:
    """The noise of a picked take."""
    bits = np.random.PCG64()
    # ty does not read a dict literal as the property's (private) TypedDict.
    bits.state = {  # ty: ignore[invalid-assignment]
        "bit_generator": "PCG64",
        "state": {"state": state[0], "inc": state[1]},
        "has_uint32": 0,
        "uinteger": 0,
    }
    return np.random.Generator(bits)


def _fade_out(sound: np.ndarray, seconds: float) -> np.ndarray:
    n = min(len(sound), int(seconds * SAMPLE_RATE))
    faded = sound.copy()
    faded[len(sound) - n :] *= np.cos(np.linspace(0, np.pi / 2, n)) ** 2
    return faded


def _add(track: np.ndarray, sound: np.ndarray, at: float, gain: float) -> None:
    start = int(SAMPLE_RATE * at)
    # Faded out: a string cut off while it still rings clicks.
    part = _fade_out(sound[: len(track) - start], 0.25)
    track[start : start + len(part)] += gain * part


def _pluck(rng: np.random.Generator, hz: float, seconds: float, cents: float = 0) -> np.ndarray:
    """A Karplus-Strong string, tuned by resampling. `cents`: pressed up by that much after the pluck."""
    n = int(SAMPLE_RATE * seconds)
    period = int(SAMPLE_RATE / hz)
    line = rng.uniform(-1, 1, period)
    for _ in range(2):
        line = 0.5 * (line + np.roll(line, 1))
    # Plucked near the bridge: a comb.
    line = line - 0.6 * np.roll(line, period // 7)
    out = np.empty(int(n * 1.1) + period)
    loss = 0.5 ** (1 / (hz * 0.42))
    for i in range(0, len(out), period):
        out[i : i + period] = line[: len(out[i : i + period])]
        line = loss * (0.82 * line + 0.18 * np.roll(line, 1))
    pressed = np.clip((np.arange(n) / SAMPLE_RATE - 0.10) / 0.10, 0, 1)
    rate = hz / (SAMPLE_RATE / period) * 2 ** (cents / 1200 * pressed)
    return np.interp(np.cumsum(rate) - rate[0], np.arange(len(out)), out)


def _band(noise: np.ndarray, low: float, high: float) -> np.ndarray:
    spectrum = np.fft.rfft(noise)
    hz = np.fft.rfftfreq(len(noise), 1 / SAMPLE_RATE)
    spectrum *= 1 / (1 + (low / np.maximum(hz, 1)) ** 4) / (1 + (hz / high) ** 4)
    return np.fft.irfft(spectrum, len(noise))


def _hall(rng: np.random.Generator, x: np.ndarray, seconds: float, wet: float) -> np.ndarray:
    """A wooden hall: noise that dies away, darker than the sound itself."""
    t = np.arange(int(SAMPLE_RATE * seconds)) / SAMPLE_RATE
    response = _band(rng.standard_normal(len(t)), 200, 5000) * np.exp(-6.9 * t / seconds)
    response[: int(0.012 * SAMPLE_RATE)] = 0
    response /= np.sqrt(np.sum(response**2))
    n = len(x) + len(response)
    return x + wet * np.fft.irfft(np.fft.rfft(x, n) * np.fft.rfft(response, n), n)[: len(x)]


def _finish(track: np.ndarray) -> np.ndarray:
    """Centred, without a click at either end."""
    track = track - np.mean(track)
    attack = int(0.002 * SAMPLE_RATE)
    track[:attack] *= np.linspace(0, 1, attack)
    track = _fade_out(track, 0.5)
    return track * 0.5 / np.max(np.abs(track))


def koto() -> np.ndarray:
    rng = _rng(KOTO_STATE)
    track = np.zeros(int(SAMPLE_RATE * KOTO_SECONDS))
    at = 0.02
    for i, hz in enumerate(RUN_HZ):
        _add(track, _pluck(rng, hz, 1.4), at, 0.42 + 0.035 * i)
        at += 0.075 - 0.003 * i
    at += 0.14
    for hz, gain in CHORD_HZ:
        _add(track, _pluck(rng, hz, 2.2), at, gain)
        at += 0.018
    _add(track, _pluck(rng, PRESSED_HZ, 2.2, PRESSED_CENTS), at, PRESSED_GAIN)
    return _finish(_hall(rng, track, 1.5, 0.3))


def _smooth(curve: np.ndarray, kernel: np.ndarray) -> np.ndarray:
    return np.convolve(curve, kernel, "same")


def shakuhachi() -> np.ndarray:
    rng = _rng(SHAKUHACHI_STATE)
    t = np.arange(int(SAMPLE_RATE * SHAKUHACHI_SECONDS)) / SAMPLE_RATE
    at, hz, loud = (np.array(column) for column in zip(*FLUTE_LINE, strict=True))
    kernel = np.hanning(int(0.03 * SAMPLE_RATE))
    kernel /= kernel.sum()
    half = len(kernel) // 2
    pitch = _smooth(np.pad(np.interp(t, at, hz), half, mode="edge"), kernel)[half:][: len(t)]
    level = _smooth(np.interp(t, at, loud), kernel)
    # The vibrato comes in on the long note and gets faster.
    depth = np.interp(t, [1.5, 2.1, 3.4], [0, 1, 1])
    beat = np.interp(t, [1.5, 3.0], [4.2, 5.6])
    wobble = depth * np.sin(2 * np.pi * np.cumsum(beat) / SAMPLE_RATE)
    level = level * (1 + 0.22 * wobble)
    phase = 2 * np.pi * np.cumsum(pitch * (1 + 0.011 * wobble)) / SAMPLE_RATE
    tone = np.sin(phase) + 0.05 * np.sin(4 * phase)
    # Blown harder, the tone gets brighter.
    tone += level * (0.34 * np.sin(2 * phase + 0.4) + 0.16 * np.sin(3 * phase))
    # Breath all along, with a puff at the first note and at the leap to the high one.
    puffs = 0.5 * np.exp(-(((t - 0.05) / 0.05) ** 2)) + 0.4 * np.exp(-(((t - 1.16) / 0.05) ** 2))
    breath = _band(rng.standard_normal(len(t)), 900, 5200)
    breath *= (0.10 + puffs) * (1 + 0.6 * np.sin(phase))
    track = tone * level + 0.9 * breath * np.sqrt(np.maximum(level, 0))
    return _finish(_hall(rng, track, 2.2, 0.45))


def _loudness(path: Path) -> tuple[float, float]:
    """Integrated loudness (LUFS) and true peak (dB)."""
    command = ["ffmpeg", "-hide_banner", "-i", str(path), "-af", "apad=pad_dur=1,ebur128=peak=true"]
    log = subprocess.run([*command, "-f", "null", "-"], capture_output=True, text=True).stderr
    summary = log[log.rindex("Summary") :]
    level = re.search(r"I:\s+(-?[\d.]+)", summary)
    peak = re.search(r"Peak:\s+(-?[\d.]+)", summary)
    if level is None or peak is None:
        raise RuntimeError("ffmpeg reported no loudness")
    return float(level[1]), float(peak[1])


def _write_wav(path: Path, sound: np.ndarray) -> None:
    with wave.open(str(path), "wb") as file:
        file.setnchannels(1)
        file.setsampwidth(2)
        file.setframerate(SAMPLE_RATE)
        file.writeframes((np.clip(sound, -1, 1) * 32767).astype("<i2").tobytes())


def _write_clip(name: str, sound: np.ndarray, target: float) -> None:
    out = SOUND_DIR / name
    with tempfile.TemporaryDirectory() as folder:
        wav = Path(folder) / "clip.wav"
        _write_wav(wav, sound)
        level, peak = _loudness(wav)
        _write_wav(wav, sound * 10 ** (min(target - level, MAX_PEAK_DB - peak) / 20))
        encode = ["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-b:a", "128k", str(out)]
        subprocess.run(encode, check=True)
    level, peak = _loudness(out)
    print(f"{out.name}: {level:.1f} LUFS, peak {peak:.1f} dB, {out.stat().st_size // 1024} KB")


def main() -> None:
    target, _ = _loudness(SOUND_DIR / "WinChime.mp3")
    _write_clip("Belt.mp3", koto(), target)
    _write_clip("Sparring.mp3", shakuhachi(), target)


if __name__ == "__main__":
    main()
