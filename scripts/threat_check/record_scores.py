"""Record the engine's score of every key move only the material side found (Phase 282 D-45), and the
player's best defences to a contested pawn win (rule round 10).

The grader asks the engine about such a move before it counts (the veto, `threat_search.grade_with_veto`).
Engine evals differ between machines, so the reports and the fixture grade recorded scores, like the
engine lines (`record_lines.py`) and the material search (`record_material.py`), which this script
reads and does not change. Re-run it after a rule change that can put other moves in a key: a move
without a recorded score counts as not vetoed. `--keep` keeps what is recorded and searches only
what the rules ask for beyond it, so a rule round does not move the recorded engine numbers.

Usage (the committed recording):
    uv run python scripts/threat_check/record_scores.py --out reports/threat-check/data/move_scores.json.gz

The grader fixture carries the scores per entry (`scores`); `--fixture` records those in place:
    uv run python scripts/threat_check/record_scores.py \\
        --fixture tests/fixtures/threat_check/grader_fixture.json
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402

from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_grader import (  # noqa: E402
    DEFAULT_RULES,
    EngineLine,
    classify_threat,
    null_move_board,
)
from app.services.threat_search import (  # noqa: E402
    SearchFn,
    pool_search,
    search_defences,
    search_move,
    search_player_es,
)
from scripts.threat_check import calibrate  # noqa: E402
from scripts.threat_check.calibrate import (  # noqa: E402
    Item,
    engine_lines,
    is_asked,
    material_search,
    move_defences,
    move_scores,
    with_scores,
)

_DATA = _REPO_ROOT / "reports" / "threat-check" / "data"
_DEFAULT_WORKERS = 12


def _line_json(line: EngineLine) -> dict[str, Any]:
    return {"pv": list(line.pv), "cp": line.cp, "mate": line.mate}


async def record_item(item: Item, search: SearchFn, *, keep: bool = False) -> dict[str, Any]:
    """The scores the question needs, in the shape of a recorded engine line, the player's ES
    searched as deep (D-48), and the defences to its contested moves. Empty when it needs none.
    `keep`: start from what is recorded."""
    board = chess.Board(item["fen"])
    null_board = null_move_board(board)
    material = material_search(item, DEFAULT_RULES)
    kept = with_scores(item) if keep else {}
    scores = move_scores(kept)
    es_before: float | None = kept.get("scores_es_before")
    defences = move_defences(kept)
    while True:
        verdict = await asyncio.to_thread(
            classify_threat,
            board,
            item["es_before"],
            engine_lines(item),
            material=material,
            scores=tuple(scores),
            scores_es_before=es_before,
            defences=defences,
        )
        if not verdict.unscored and not verdict.contested:
            out: dict[str, Any] = {}
            if scores:
                out = {
                    "scores_es_before": es_before,
                    "scores": [_line_json(line) for line in scores],
                }
            if defences:
                out["defences"] = {
                    move: [_line_json(line) for line in lines] for move, lines in defences.items()
                }
            return out
        if es_before is None and verdict.unscored:
            es_before = await search_player_es(board, search, deep=True)
            if es_before is None:
                raise SystemExit(f"engine failed on {item['id']}")
        for move in verdict.unscored:
            line = await search_move(null_board, move, search)
            if line is None:
                raise SystemExit(f"engine failed on {item['id']} {move}")
            scores.append(line)
        for move in verdict.contested:
            replies = await search_defences(null_board, move, search)
            if replies is None:
                raise SystemExit(f"engine failed on {item['id']} {move}")
            defences[move] = list(replies)


async def record_all(items: list[Item], workers: int, *, keep: bool) -> dict[str, dict[str, Any]]:
    pool = EnginePool(size=workers)
    await pool.start()
    try:
        search = pool_search(pool)
        done = await asyncio.gather(*(record_item(item, search, keep=keep) for item in items))
    finally:
        await pool.stop()
    return {item["id"]: scores for item, scores in zip(items, done, strict=True) if scores}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="where the recording of the questions goes")
    parser.add_argument("--fixture", type=Path, help="grader fixture to record in place")
    parser.add_argument("--keep", action="store_true", help="search only what is not recorded yet")
    parser.add_argument("--workers", type=int, default=_DEFAULT_WORKERS)
    args = parser.parse_args()
    if bool(args.out) == bool(args.fixture):
        parser.error("give either --out or --fixture")
    if args.fixture:
        fixture = json.loads(args.fixture.read_text())
        scores = asyncio.run(record_all(fixture["entries"], args.workers, keep=args.keep))
        for entry in fixture["entries"]:
            entry.pop("scores", None)
            entry.pop("scores_es_before", None)
            entry.pop("defences", None)
            entry |= scores.get(entry["id"], {})
        args.fixture.write_text(json.dumps(fixture, indent=1) + "\n")
    else:
        calibrate._MATERIAL.update(calibrate.load_material(_DATA / "material_wins.json.gz"))
        names = ("seed", "anchor", "leadin")
        items = [i for name in names for i in calibrate.load(_DATA / f"{name}_lines.json.gz")]
        if args.keep:
            calibrate._SCORES.update(calibrate.load_scores(_DATA / "move_scores.json.gz"))
        asked = [i for i in items if is_asked(i)]
        scores = asyncio.run(record_all(asked, args.workers, keep=args.keep))
        payload = json.dumps(dict(sorted(scores.items())), separators=(",", ":")).encode()
        args.out.write_bytes(gzip.compress(payload, mtime=0))
    scored = sum(len(s.get("scores", [])) for s in scores.values())
    defended = sum(len(s.get("defences", {})) for s in scores.values())
    print(f"{len(scores)} questions, {scored} moves scored, defences to {defended} moves")


if __name__ == "__main__":
    main()
