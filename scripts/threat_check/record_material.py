"""Record the material search of every recorded Threat Check position (Phase 273 D-55).

The material test (`app/services/threat_material.py`) is deterministic but slow in Python (about
0.7 s for a median position), so the calibration report reads its results from a recording instead
of searching 2,500 positions on every run. Re-run this after any change to the search or to its
constants in `app/services/threat_check_rules.py`.

Usage (the committed recordings):
    D=reports/threat-check/data
    uv run python scripts/threat_check/record_material.py \\
        $D/seed_lines.json.gz $D/anchor_lines.json.gz $D/leadin_lines.json.gz \\
        --out $D/material_wins.json.gz
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402

from app.services.threat_grader import null_move_board  # noqa: E402
from app.services.threat_material import forced_wins, win_json  # noqa: E402

_CHUNK = 4


def record(job: tuple[str, str]) -> tuple[str, dict[str, Any]] | None:
    item_id, fen = job
    board = chess.Board(fen)
    if board.is_check():
        return None
    started = time.perf_counter()
    result = forced_wins(null_move_board(board))
    return item_id, {
        "wins": [win_json(win) for win in result.wins],
        "complete": result.complete,
        "nodes": result.nodes,
        "secs": round(time.perf_counter() - started, 3),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("recordings", type=Path, nargs="+", help="record_lines.py outputs")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = parser.parse_args()
    jobs: dict[str, str] = {}
    for path in args.recordings:
        raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
        for item in json.loads(raw):
            if "lines" in item:
                jobs[item["id"]] = item["fen"]
    started = time.perf_counter()
    out: dict[str, dict[str, Any]] = {}
    with Pool(args.workers) as pool:
        for done in pool.imap_unordered(record, jobs.items(), chunksize=_CHUNK):
            if done is not None:
                out[done[0]] = done[1]
    payload = json.dumps(dict(sorted(out.items())), separators=(",", ":")).encode()
    args.out.write_bytes(gzip.compress(payload, mtime=0))
    secs = sorted(entry["secs"] for entry in out.values())
    capped = sum(not entry["complete"] for entry in out.values())
    print(
        f"{len(out)} positions in {time.perf_counter() - started:.0f} s; per position median "
        f"{secs[len(secs) // 2]:.2f} s, p90 {secs[int(len(secs) * 0.9)]:.2f} s, max {secs[-1]:.2f} s;"
        f" node cap reached in {capped}"
    )


if __name__ == "__main__":
    main()
