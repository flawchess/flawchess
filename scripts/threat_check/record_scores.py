"""Record the engine's score of every key move only the material side found (Phase 282 D-45).

The grader asks the engine about such a move before it counts (the veto, `threat_search.grade_with_veto`).
Engine evals differ between machines, so the reports and the fixture grade recorded scores, like the
engine lines (`record_lines.py`) and the material search (`record_material.py`), which this script
reads and does not change. Re-run it after a rule change that can put other moves in a key: a move
without a recorded score counts as not vetoed.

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
    search_move,
    search_player_es,
)
from scripts.threat_check import calibrate  # noqa: E402
from scripts.threat_check.calibrate import Item, engine_lines, is_asked, material_search  # noqa: E402

_DATA = _REPO_ROOT / "reports" / "threat-check" / "data"
_DEFAULT_WORKERS = 12


async def record_item(item: Item, search: SearchFn) -> dict[str, Any]:
    """The scores the question needs, in the shape of a recorded engine line, and the player's ES
    searched as deep (D-48). Empty when it needs none."""
    board = chess.Board(item["fen"])
    null_board = null_move_board(board)
    material = material_search(item, DEFAULT_RULES)
    scores: list[EngineLine] = []
    es_before: float | None = None
    while True:
        verdict = await asyncio.to_thread(
            classify_threat,
            board,
            item["es_before"],
            engine_lines(item),
            material=material,
            scores=tuple(scores),
            scores_es_before=es_before,
        )
        if not verdict.unscored:
            if not scores:
                return {}
            recorded = [{"pv": list(line.pv), "cp": line.cp, "mate": line.mate} for line in scores]
            return {"scores_es_before": es_before, "scores": recorded}
        if es_before is None:
            es_before = await search_player_es(board, search, deep=True)
            if es_before is None:
                raise SystemExit(f"engine failed on {item['id']}")
        for move in verdict.unscored:
            line = await search_move(null_board, move, search)
            if line is None:
                raise SystemExit(f"engine failed on {item['id']} {move}")
            scores.append(line)


async def record_all(items: list[Item], workers: int) -> dict[str, dict[str, Any]]:
    pool = EnginePool(size=workers)
    await pool.start()
    try:
        search = pool_search(pool)
        done = await asyncio.gather(*(record_item(item, search) for item in items))
    finally:
        await pool.stop()
    return {item["id"]: scores for item, scores in zip(items, done, strict=True) if scores}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, help="where the recording of the questions goes")
    parser.add_argument("--fixture", type=Path, help="grader fixture to record in place")
    parser.add_argument("--workers", type=int, default=_DEFAULT_WORKERS)
    args = parser.parse_args()
    if bool(args.out) == bool(args.fixture):
        parser.error("give either --out or --fixture")
    if args.fixture:
        fixture = json.loads(args.fixture.read_text())
        scores = asyncio.run(record_all(fixture["entries"], args.workers))
        for entry in fixture["entries"]:
            entry.pop("scores", None)
            entry.pop("scores_es_before", None)
            entry |= scores.get(entry["id"], {})
        args.fixture.write_text(json.dumps(fixture, indent=1) + "\n")
    else:
        calibrate._MATERIAL.update(calibrate.load_material(_DATA / "material_wins.json.gz"))
        names = ("seed", "anchor", "leadin")
        items = [i for name in names for i in calibrate.load(_DATA / f"{name}_lines.json.gz")]
        scores = asyncio.run(record_all([i for i in items if is_asked(i)], args.workers))
        payload = json.dumps(dict(sorted(scores.items())), separators=(",", ":")).encode()
        args.out.write_bytes(gzip.compress(payload, mtime=0))
    print(f"{len(scores)} questions, {sum(len(s['scores']) for s in scores.values())} moves scored")


if __name__ == "__main__":
    main()
