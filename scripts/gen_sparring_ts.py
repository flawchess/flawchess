"""Generate frontend/src/generated/sparring.ts from app/services/sparring_rules.py.

The Python registry is the single source of every Sparring number (Phase 288). The client reads only
the ones it shows or acts on. CI runs the script and `git diff --exit-code` on the output.

Usage:
    uv run python scripts/gen_sparring_ts.py           # write
    uv run python scripts/gen_sparring_ts.py --check   # exit 1 on drift
"""

import sys
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_REPO_ROOT))

from app.services import sparring_rules as rules  # noqa: E402

_OUTPUT = _REPO_ROOT / "frontend" / "src" / "generated" / "sparring.ts"

# (name, comment) in output order; every value is read from the registry.
_CONSTANTS: tuple[tuple[str, str], ...] = (
    ("ROUTINE_FROM_PLY", "D-56: no routine before this ply (0-based)"),
    ("SPARRING_THREAT_POINTS", "D3: correct threat arrow"),
    ("SPARRING_SMALLER_THREAT_POINTS", "D-13: an arrow on a smaller threat next to a bigger one"),
    ("SPARRING_NO_THREAT_POINTS", "D3: correct 'No threat'"),
    ("CRITICAL_GUESS_POINTS", "D4: the guess, one critical move or several"),
    ("CRITICAL_MOVE_MAX_POINTS", "D4, D-92: the best move at a critical position"),
    ("MAX_TAKEN_BACK", "D-67: moves taken back that are stored for one turn"),
    ("MIN_SCORED_TURNS_TO_BANK", "D-99: scored moves before a decided game is banked"),
    ("MAX_SCORED_TURNS", "D10: scored moves a game at most"),
    ("GOAL_MIN_RESIGN_MOVE", "D7: a game resigned before this move does not count to the goal"),
    ("BOARD_MAX_RATING_DEFICIT", "D8: a bot weaker than the player by more does not count"),
    ("BOARD_MAX_RATING_DEFICIT_ESTIMATED", "the same for a rating estimated from bot games"),
    ("BOT_RATING_MIN_GAMES", "bot games from which a rating is estimated"),
    ("BOARD_ALWAYS_COUNTS_FROM", "D-54: bots from this rating up always count"),
    ("SCORE_QUALIFY_MIN_GAMES", "D-23: games a week from which the Score % is ranked"),
    ("SCORE_FULL_GAME_POINTS", "D-92: possible points of a full game, the least a belt needs"),
    ("BELT_LADDER", "Phase 291: the belts of a row from the lowest, with the Score % a win needs"),
    ("MIN_BASE_SECONDS", "D6: base time of the fastest time control"),
    ("ANSWER_WAIT_LIMIT_MS", "D2: after this long a question stays unscored"),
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
        "// Source: app/services/sparring_rules.py",
        "// Regenerate with: uv run python scripts/gen_sparring_ts.py",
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
                f"DRIFT: {relative} is out of date. Run scripts/gen_sparring_ts.py.",
                file=sys.stderr,
            )
            sys.exit(1)
        print(f"OK: {relative} is up to date.")
        return
    _OUTPUT.write_text(content, encoding="utf-8")
    print(f"Wrote {relative}")


if __name__ == "__main__":
    main()
