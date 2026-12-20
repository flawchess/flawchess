"""Generate frontend/src/generated/threatCheck.ts from app/services/threat_check_rules.py.

The Python registry is the single source of every Threat Check number (Phase 273 D-14, AC-2). The
drill UI reads the timer and points from here, and the TypeScript port of the grader core
(SEED-261204-eji) reads the thresholds. CI runs the script and `git diff --exit-code` on the output.

Usage:
    uv run python scripts/gen_threat_check_ts.py           # write
    uv run python scripts/gen_threat_check_ts.py --check   # exit 1 on drift
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from app.services import threat_check_rules as rules  # noqa: E402

_OUTPUT = _REPO_ROOT / "frontend" / "src" / "generated" / "threatCheck.ts"

# (name, comment) in output order; every value is read from the registry.
_CONSTANTS: tuple[tuple[str, str], ...] = (
    ("THREAT_MIN_MATERIAL", "D-55 material test: forced net win that makes a threat (pawn units)"),
    ("THREAT_MATERIAL_TIER_MARGIN", "D-62 material test: slack below the heaviest forced win"),
    ("THREAT_LINE_DEPTH", "D-55 material test: plies searched after the threat move"),
    ("MATERIAL_SEARCH_QUIESCENCE_PLIES", "D-55 material test: plies of captures played out"),
    ("MATERIAL_SEARCH_CHECK_EXTENSIONS", "D-55 material test: check extensions per line"),
    ("MATERIAL_SEARCH_NODE_CAP", "D-55 material test: node budget (no question past it)"),
    ("THREAT_ES_DROP", "D-55 engine test: a threat costs the player at least this ES"),
    ("THREAT_STANDOUT_ES_MARGIN", "D-55 engine test: and this much more than the last line"),
    ("THREAT_SEARCH_NODES", "D-22: node budget of the null-move search"),
    ("THREAT_SEARCH_MULTIPV", "D-22: MultiPV lines of the null-move search"),
    ("QUESTION_ES_LOW", "D-18, D-56: no question below this player ES"),
    ("QUESTION_ES_HIGH", "D-18, D-56: no question above this player ES"),
    ("QUESTION_SECONDS", "D-11: seconds per question"),
    ("MOVE_ANIMATION_MS", "D-09: animation per game move before a question's clock starts"),
    ("FEEDBACK_HOLD_MS", "283 D-19: an answer's feedback hold before the next moves play"),
    ("THREAT_POINTS", "D-12: correct threat arrow"),
    ("SMALLER_THREAT_POINTS", "D-70: an arrow on a smaller threat next to a bigger one"),
    ("NO_THREAT_POINTS", "D-12: correct 'No threat'"),
    ("UNCLEAR_POINTS", "D-16: accepted answer on an unclear position"),
    ("BETTER_MOVE_POINTS", "282 D-33: a good or decent move after the last question"),
)


def _ts_value(value: object) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, tuple):
        return "[" + ", ".join(_ts_value(item) for item in value) + "] as const"
    if isinstance(value, int):
        return f"{value:_}" if abs(value) >= 10_000 else str(value)
    return repr(value)


def _render() -> str:
    lines = [
        "// AUTO-GENERATED — do not edit by hand.",
        "// Source: app/services/threat_check_rules.py",
        "// Regenerate with: uv run python scripts/gen_threat_check_ts.py",
        "",
    ]
    for name, comment in _CONSTANTS:
        lines.append(f"// {comment}")
        lines.append(f"export const {name} = {_ts_value(getattr(rules, name))};")
    return "\n".join(lines) + "\n"


def main() -> None:
    content = _render()
    relative = _OUTPUT.relative_to(_REPO_ROOT)
    if "--check" in sys.argv:
        if not _OUTPUT.exists() or _OUTPUT.read_text(encoding="utf-8") != content:
            print(
                f"DRIFT: {relative} is out of date. Run scripts/gen_threat_check_ts.py.",
                file=sys.stderr,
            )
            sys.exit(1)
        print(f"OK: {relative} is up to date.")
        return
    _OUTPUT.write_text(content, encoding="utf-8")
    print(f"Wrote {relative}")


if __name__ == "__main__":
    main()
