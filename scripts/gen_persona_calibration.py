"""Generate the shipping per-persona calibration artifact.

Reads `reports/data/persona-calibration.json` (Task 1's fit output — 36
`PersonaId`-keyed entries, `scripts/calibration_persona_fit.py`) and produces
`frontend/src/generated/personaCalibration.ts`: a `Record<PersonaId, {
botElo: number; label: string }>`, and `app/services/persona_labels.py`, the
same labels as numbers for the server.

Pipeline per style column: the 9 ratings must ascend by RUNG (not `bot_elo` —
two rungs may already collide on `bot_elo` post-retargeting). A bot out of
order is refused: it needs another engine setting, not another label. (Until
Phase 289 such bots were pooled with their neighbours, which let a new bot move
the label of an old one.) D-03 rounds the rating to the nearest 50. The top rung is labelled with a lower limit instead ("2400+"):
humans scored about 1 point in 66 games against it, which makes weaker
unlikely but says little about how much stronger. (Until 2026-12 a ceiling of 1800 stood
here, D-07; `reports/bots/bot-strength-2026-12-24.md`.)

`botElo` in the output Record is the D-01 retargeted engine-facing value
(the DISPLAY label comes from `approx_blitz`).

CI-drift-checked exactly like `botStrengthCurves.ts` (`--check` mode +
`git diff --exit-code`, mirrors `gen_bot_strength_curves.py:302-330`).

Usage (local dev, writes the generated TS + rewrites the JSON):
    uv run python scripts/gen_persona_calibration.py

Usage (drift check — exits 1 if the committed output differs from a fresh render):
    uv run python scripts/gen_persona_calibration.py --check
"""

from __future__ import annotations

import json
import math
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent
_INPUT = _REPO_ROOT / "reports" / "data" / "persona-calibration.json"
_LOOKUP_JSON = _REPO_ROOT / "reports" / "data" / "persona-calibration.json"
_TS_OUTPUT = _REPO_ROOT / "frontend" / "src" / "generated" / "personaCalibration.ts"
_PY_OUTPUT = _REPO_ROOT / "app" / "services" / "persona_labels.py"

# T-184-02-01 / D-08: every preset must consume exactly 36 personas across
# exactly 4 styles x 9 rungs each — none may be silently dropped.
EXPECTED_PERSONA_COUNT = 36
EXPECTED_STYLE_COUNT = 4
EXPECTED_RUNGS_PER_STYLE = 9

# The 4 named styles, in the SAME display order as
# `frontend/src/lib/personas/personaRegistry.ts`'s `STYLE_SECTION_ORDER` —
# purely for deterministic/readable output ordering, no behavior depends on it.
STYLE_ORDER = ("Attacker", "Trickster", "Grinder", "Wall")

# The rung whose rating the human games bound from below only, and that bound. Players made 1.1
# points in 66 games against it; a bot of 2400 would have given them about 5, one of 2550 about 2.
OPEN_ENDED_RUNG = 1800
OPEN_ENDED_RATING = 2400

# D-03: labels round to the nearest 50.
ROUND_STEP = 50


def _style_from_persona_id(persona_id: str) -> str:
    """Derives a persona's style from its id (`'attacker-1200' -> 'Attacker'`).

    `persona-calibration.json`'s per-persona records deliberately carry no
    `style` field (Task 1's literal output shape) — the id itself is the
    single source of truth, mirroring `personaId()`'s
    `${style.toLowerCase()}-${rung}` construction in `personaRegistry.ts`.
    """
    prefix = persona_id.split("-", 1)[0]
    return prefix[:1].upper() + prefix[1:]


def load_persona_calibration(path: str) -> dict[str, dict[str, Any]]:
    """Fail-loud loader/validator for Task 1's fit output (T-184-02-01).

    Never coerces a missing/malformed field to a default — mirrors
    `gen_bot_strength_curves.py`'s `load_internal_scale` idiom. Raises
    `ValueError` if the input lacks exactly `EXPECTED_PERSONA_COUNT` personas
    or any style column lacks exactly `EXPECTED_RUNGS_PER_STYLE` distinct rungs.
    """
    with open(path, encoding="utf-8") as f:
        payload = json.load(f)
    personas = payload.get("personas")
    if not personas or len(personas) != EXPECTED_PERSONA_COUNT:
        raise ValueError(
            f"load_persona_calibration: {path!r} has "
            f"{len(personas) if personas else 0} persona entries, expected exactly {EXPECTED_PERSONA_COUNT}"
        )

    by_style: dict[str, dict[int, str]] = {}
    for persona_id, entry in personas.items():
        style = _style_from_persona_id(persona_id)
        rung = int(entry["rung"])
        by_style.setdefault(style, {})
        if rung in by_style[style]:
            raise ValueError(
                f"load_persona_calibration: duplicate rung {rung} in style {style!r} "
                f"(persona_ids {by_style[style][rung]!r} and {persona_id!r})"
            )
        by_style[style][rung] = persona_id

    if len(by_style) != EXPECTED_STYLE_COUNT:
        raise ValueError(
            f"load_persona_calibration: expected exactly {EXPECTED_STYLE_COUNT} styles, "
            f"got {sorted(by_style)!r}"
        )
    for style, rungs in by_style.items():
        if len(rungs) != EXPECTED_RUNGS_PER_STYLE:
            raise ValueError(
                f"load_persona_calibration: style {style!r} has {len(rungs)} rungs "
                f"{sorted(rungs)!r}, expected exactly {EXPECTED_RUNGS_PER_STYLE}"
            )

    return personas


def _rounded(rating: float) -> int:
    return round(rating / ROUND_STEP) * ROUND_STEP


def label_for(rung: int, rating: float) -> str:
    """`~1250`, or `2400+` for the top rung.

    Raises `ValueError` when a lower rung would reach the top one's limit: the column would no longer
    ascend, and the limit has to be looked at again.
    """
    if rung == OPEN_ENDED_RUNG:
        return f"{OPEN_ENDED_RATING}+"
    rounded = _rounded(rating)
    if rounded >= OPEN_ENDED_RATING:
        raise ValueError(f"label_for: rung {rung} reaches {rounded}, the top rung's lower limit")
    return f"~{rounded}"


def compute_artifact(personas: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """`PersonaId -> {botElo, label}`. Raises `ValueError` when a style's bots are not in ascending order."""
    by_style: dict[str, list[tuple[int, str]]] = {}
    for persona_id, entry in personas.items():
        style = _style_from_persona_id(persona_id)
        by_style.setdefault(style, []).append((int(entry["rung"]), persona_id))

    artifact: dict[str, dict[str, Any]] = {}
    for rung_ids in by_style.values():
        rung_ids.sort()  # ascending by RUNG, never bot_elo (Pitfall 1)
        for (_, weaker), (_, stronger) in pairwise(rung_ids):
            low, high = (float(personas[bot]["approx_blitz"]) for bot in (weaker, stronger))
            if low > high or _rounded(low) == _rounded(high):
                raise ValueError(
                    f"compute_artifact: {weaker} ({low:.0f}) is not weaker than {stronger} ({high:.0f}) "
                    "by a step of the labels. Change the setting of the newer bot and measure it again."
                )
        for rung, persona_id in rung_ids:
            entry = personas[persona_id]
            artifact[persona_id] = {
                "botElo": int(entry["bot_elo"]),
                "label": label_for(rung, float(entry["approx_blitz"])),
            }

    return artifact


def _render_lookup_json(artifact: dict[str, dict[str, Any]], source_payload: dict[str, Any]) -> str:
    """Rewrites `persona-calibration.json` with the rounded
    labels folded back in (traceability sibling, mirrors
    `gen_bot_strength_curves.py`'s two-output convention)."""
    payload = dict(source_payload)
    personas = payload.get("personas", {})
    for persona_id, calc in artifact.items():
        if persona_id in personas:
            personas[persona_id] = {
                **personas[persona_id],
                "label": calc["label"],
            }
    payload["personas"] = personas
    return json.dumps(payload, indent=2, sort_keys=True) + "\n"


def _persona_ids_in_order(artifact: dict[str, dict[str, Any]]) -> list[str]:
    """Orders PersonaId keys by STYLE_ORDER then ascending rung — purely for
    readable, deterministic TS output (no behavior depends on key order)."""

    def sort_key(persona_id: str) -> tuple[int, int]:
        style = _style_from_persona_id(persona_id)
        style_idx = STYLE_ORDER.index(style) if style in STYLE_ORDER else len(STYLE_ORDER)
        rung = int(persona_id.rsplit("-", 1)[1])
        return (style_idx, rung)

    return sorted(artifact, key=sort_key)


def is_measured(personas: dict[str, dict[str, Any]]) -> bool:
    """True only when every persona carries a finite fitted rating.

    The `--bootstrap` fit writes `rating_vs_maia` as NaN and
    `approx_blitz = rung` — provisional placeholders, not measurements. The
    frontend disclosure popover must not claim "measured" while that is the
    case (it would assert a measurement that never happened), so this flag is
    emitted alongside the labels and flips to `true` on its own the first time
    a real sweep is fitted. NaN is the discriminator because it is exactly
    what the bootstrap path writes and no real fit can produce.
    """
    return all(math.isfinite(float(entry["rating_vs_maia"])) for entry in personas.values())


def _render_ts(artifact: dict[str, dict[str, Any]], measured: bool) -> str:
    """Builds the full TypeScript source as a single string (D-10).

    The exact bytes emitted by this function are what gets committed. CI runs
    the script and uses `git diff --exit-code` to block any drift.
    """
    entries = "\n".join(
        f"  '{persona_id}': {{ botElo: {artifact[persona_id]['botElo']}, label: '{artifact[persona_id]['label']}' }},"
        for persona_id in _persona_ids_in_order(artifact)
    )
    return (
        "// AUTO-GENERATED — do not edit by hand.\n"
        "// Source: scripts/gen_persona_calibration.py, reports/data/persona-calibration-cells.tsv\n"
        "// Regenerate with: uv run python scripts/gen_persona_calibration.py\n"
        "\n"
        "// STALENESS (D-11): changing botStyleBundles.ts style params or the anchor\n"
        "// ladder invalidates this calibration — re-run the persona sweep\n"
        "// (bin/run_persona_calibration_sweep.sh) before regenerating. No hash-guard\n"
        "// automation enforces this — it is a documented operator policy only.\n"
        "\n"
        "import type { PersonaId } from '@/lib/personas/personaRegistry';\n"
        "\n"
        "// False while the labels are provisional (`--bootstrap` fit: approx_blitz =\n"
        "// rung, ratings NaN). The ELO disclosure popover reads this so it never\n"
        "// claims a measurement that has not happened; it flips to true on the first\n"
        "// real sweep refit.\n"
        f"export const PERSONA_CALIBRATION_MEASURED = {'true' if measured else 'false'};\n"
        "\n"
        "export const PERSONA_CALIBRATION: Record<PersonaId, { botElo: number; label: string }> = {\n"
        f"{entries}\n"
        "} as const;\n"
    )


def _render_py(artifact: dict[str, dict[str, Any]]) -> str:
    """The labels as numbers, for the server's rating estimate (`app/services/sparring_rating.py`)."""
    entries = "\n".join(
        f'    "{persona_id}": {artifact[persona_id]["label"].strip("~+")},'
        for persona_id in _persona_ids_in_order(artifact)
    )
    return (
        '"""AUTO-GENERATED, do not edit by hand: the bots\' ratings as shown to the player.\n'
        "\n"
        "Source: scripts/gen_persona_calibration.py, reports/data/persona-calibration.json\n"
        "Regenerate with: uv run python scripts/gen_persona_calibration.py\n"
        "\n"
        "A game keeps the label of its day, and those from before 2026-12-24 were 200 to 600 too low. So whoever\n"
        "rates a player by stored bot games reads the bot's rating here.\n"
        '"""\n'
        "\n"
        "from typing import Final\n"
        "\n"
        "PERSONA_RATINGS: Final[dict[str, int]] = {\n"
        f"{entries}\n"
        "}\n"
    )


def main() -> None:
    check_mode = "--check" in sys.argv
    with open(_INPUT, encoding="utf-8") as f:
        source_payload = json.load(f)
    personas = load_persona_calibration(str(_INPUT))
    artifact = compute_artifact(personas)
    outputs = [
        (_render_lookup_json(artifact, source_payload), _LOOKUP_JSON),
        (_render_ts(artifact, is_measured(personas)), _TS_OUTPUT),
        (_render_py(artifact), _PY_OUTPUT),
    ]
    if check_mode:
        drifted = [
            output_path
            for content, output_path in outputs
            if not output_path.exists() or output_path.read_text(encoding="utf-8") != content
        ]
        if drifted:
            names = ", ".join(str(p.relative_to(_REPO_ROOT)) for p in drifted)
            print(
                f"DRIFT: {names} out of date. "
                "Run `uv run python scripts/gen_persona_calibration.py` to regenerate.",
                file=sys.stderr,
            )
            sys.exit(1)
        print("OK: persona calibration artifacts are up to date.")
    else:
        for content, output_path in outputs:
            output_path.parent.mkdir(parents=True, exist_ok=True)
            output_path.write_text(content, encoding="utf-8")
            print(f"Wrote {output_path.relative_to(_REPO_ROOT)}")


if __name__ == "__main__":
    main()
