"""Record the Threat Check grader's engine searches for a list of positions (Phase 273).

Engine evals differ between machines, so the fixture and the calibration report grade RECORDED
engine lines, never live searches. This script is the one place those recordings are made, through
the production search path (`app/services/threat_search.py`, the D-22 budget).

Input: a JSON list of items, each with ``id`` and ``fen`` (position P, player to move) and
optionally ``es_before`` (the player's ES in P, e.g. from stored evals) plus any other keys, which
are passed through. Output: the same items with ``es_before`` (searched when missing, then
``es_source`` = "search"), ``lines`` (the null-move MultiPV lines: ``pv``, white-POV ``cp`` /
``mate``) and ``skip`` ("check", "band" or "engine") when no question is asked.

Usage:
    uv run python scripts/threat_check/record_lines.py IN.json OUT.json [--workers 14]
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402

from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_grader import question_eligible  # noqa: E402
from app.services.threat_search import (  # noqa: E402
    SearchFn,
    pool_search,
    search_null_lines,
    search_player_es,
)

_DEFAULT_WORKERS = 14


async def record_item(item: dict[str, Any], search: SearchFn) -> dict[str, Any]:
    out = dict(item)
    board = chess.Board(item["fen"])
    if board.is_check():
        out["skip"] = "check"
        return out
    es_before = item.get("es_before")
    if es_before is None:
        es_before = await search_player_es(board, search)
        out["es_before"] = es_before
        out["es_source"] = "search"
    if es_before is None:
        out["skip"] = "engine"
        return out
    if not question_eligible(board, es_before):
        out["skip"] = "band"
        return out
    lines = await search_null_lines(board, search)
    if lines is None:
        out["skip"] = "engine"
        return out
    out["lines"] = [{"pv": list(line.pv), "cp": line.cp, "mate": line.mate} for line in lines]
    return out


async def record_all(items: list[dict[str, Any]], workers: int) -> list[dict[str, Any]]:
    pool = EnginePool(size=workers)
    await pool.start()
    try:
        search = pool_search(pool)
        return list(await asyncio.gather(*(record_item(item, search) for item in items)))
    finally:
        await pool.stop()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("infile", type=Path)
    parser.add_argument("outfile", type=Path)
    parser.add_argument("--workers", type=int, default=_DEFAULT_WORKERS)
    args = parser.parse_args()
    items = json.loads(args.infile.read_text())
    started = time.monotonic()
    recorded = asyncio.run(record_all(items, args.workers))
    elapsed = time.monotonic() - started
    args.outfile.write_text(json.dumps(recorded, indent=1) + "\n")
    asked = sum(1 for item in recorded if "lines" in item)
    print(
        f"{len(recorded)} items, {asked} questions, {elapsed:.1f}s wall on {args.workers} workers"
    )


if __name__ == "__main__":
    main()
