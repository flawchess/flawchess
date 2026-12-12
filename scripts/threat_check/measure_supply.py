"""Measure the supply of Threat Check anchor candidates per rating cell (Phase 282 D-17, AC-11).

A candidate is what the pool refill and `fill_pool.py` build windows from: a player-side blunder
with scored material, past the question floor, in a fully evaluated chess.com or lichess game of a
registered user (`_anchor_select` and `_sampled_foreign_games` in the Threat Check repository).

The database only does the counting, grouped by platform, time control and a 50-point bin of the
owner's raw rating. The script turns each group into the pinned Elo the app stores on a window
(`pinned_elo_for_mover` at the bin's midpoint), sums the groups into the cells of the fill grid and
prints a markdown report: candidates and games per cell, how many windows that supports under a
conservative yield, and whether the target stock and the slider maximum hold.

Read-only: one connection, a read-only transaction and a statement timeout. The aggregate scans
`game_flaws` once (about two and a half minutes on prod). `--rows-json` reads rows saved earlier
(the JSON the query returns) instead of querying again.

Usage:
    uv run python scripts/threat_check/measure_supply.py --db dev
    uv run python scripts/threat_check/measure_supply.py --db prod --out reports/threat-check/supply.md
    uv run python scripts/threat_check/measure_supply.py \\
        --rows-json reports/threat-check/data/supply_rows_prod_2026-12-12.json.gz
"""

from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import sys
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Final, cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.core.config import db_url_for_target  # noqa: E402
from app.schemas.normalization import Platform, TimeControlBucket  # noqa: E402
from app.services.best_move_candidates import pinned_elo_for_mover  # noqa: E402
from app.services.threat_check_rules import (  # noqa: E402
    MIN_QUESTION_PLY,
    POOL_FILL_CELL_TARGET,
    POOL_FILL_CELL_WIDTH,
    POOL_FILL_MAX_ELO,
    POOL_FILL_MIN_ELO,
    POOL_RATING_BAND,
    THREAT_CHECK_SIZE_MAX,
    pool_fill_cells,
)

RAW_BIN_WIDTH: Final[int] = 50
STATEMENT_TIMEOUT_MS: Final[int] = 600_000
# Share of searched candidates that become a window. The dev fill of 2026-12-12 under the final
# rules stored 303 windows for 850 rejections (26%); the higher and lower bands have not been
# measured, so the report plans with a slightly lower figure.
PLANNED_YIELD: Final[float] = 0.25
# Throughput of one `fill_pool.py` process, measured by the same dev run: 303 windows in 1,034 s
# with 4 engines (6.5 searches per stored window, rejections included). The grader's material
# search is Python in the script's one process and takes most of a core, so more engines do not
# make one process faster; two processes on disjoint cell ranges do.
FILL_WINDOWS_PER_MINUTE: Final[float] = 17.6

# The player moved at an even ply when White (ply is 0-based). Severity 2 is a blunder.
_ROWS_SQL: Final[str] = f"""
SELECT g.platform,
       g.time_control_bucket AS tc,
       coalesce(g.time_control_str LIKE '%/%', false) AS corr,
       (floor((CASE WHEN g.user_color = 'white' THEN g.white_rating ELSE g.black_rating END)
              / {RAW_BIN_WIDTH}.0) * {RAW_BIN_WIDTH})::int AS bin,
       count(*) AS anchors,
       count(DISTINCT f.game_id) AS games
FROM game_flaws f
JOIN games g ON g.id = f.game_id AND g.user_id = f.user_id
JOIN users u ON u.id = g.user_id
WHERE f.severity = 2
  AND f.material_loss IS NOT NULL
  AND f.ply >= {MIN_QUESTION_PLY}
  AND ((f.ply % 2 = 0) = (g.user_color = 'white'))
  AND g.full_evals_completed_at IS NOT NULL
  AND g.platform IN ('chess.com', 'lichess')
  AND NOT u.is_guest
GROUP BY 1, 2, 3, 4
"""


@dataclass(frozen=True)
class CellSupply:
    low: int
    high: int
    candidates: int
    games: int

    @property
    def windows_supported(self) -> int:
        """Windows the cell can yield: one per game at most, at the planned yield."""
        return int(min(self.games, self.candidates * PLANNED_YIELD))


def pinned_elo(row: Mapping[str, Any]) -> int | None:
    """The pinned Elo of a group, taken at the midpoint of its raw-rating bin."""
    if row["bin"] is None:
        return None
    raw = int(row["bin"]) + RAW_BIN_WIDTH // 2
    return round(
        pinned_elo_for_mover(
            raw_rating=raw,
            platform=cast(Platform, row["platform"]),
            time_control_bucket=cast(TimeControlBucket | None, row["tc"]),
            is_correspondence=bool(row["corr"]),
        )
    )


def supply_per_cell(rows: Sequence[Mapping[str, Any]]) -> list[CellSupply]:
    cells = pool_fill_cells()
    candidates = dict.fromkeys(cells, 0)
    games = dict.fromkeys(cells, 0)
    for row in rows:
        elo = pinned_elo(row)
        if elo is None:
            continue
        cell = next((c for c in cells if c[0] <= elo < c[1]), cells[-1])
        candidates[cell] += int(row["anchors"])
        games[cell] += int(row["games"])
    return [
        CellSupply(low, high, candidates[(low, high)], games[(low, high)]) for low, high in cells
    ]


def render(cells: Sequence[CellSupply], *, source: str) -> str:
    total_candidates = sum(c.candidates for c in cells)
    total_target = POOL_FILL_CELL_TARGET * len(cells)
    short = [c for c in cells if c.windows_supported < POOL_FILL_CELL_TARGET]
    thinnest = min(cells, key=lambda c: c.windows_supported)
    cells_per_band = (2 * POOL_RATING_BAND) // POOL_FILL_CELL_WIDTH
    band_stock = cells_per_band * POOL_FILL_CELL_TARGET
    fill_minutes = total_target / FILL_WINDOWS_PER_MINUTE
    lines = [
        "# Threat Check supply per rating cell",
        "",
        f"Source: {source}. Candidates are player-side blunders with scored material from ply "
        f"{MIN_QUESTION_PLY} on, in fully evaluated chess.com and lichess games of registered users.",
        "",
        f"- Candidates in total: {total_candidates:,}",
        f"- Grid: {len(cells)} cells of {POOL_FILL_CELL_WIDTH} pinned Elo from {POOL_FILL_MIN_ELO} "
        f"to {POOL_FILL_MAX_ELO} (the ladder a window's `responder_elo` is clamped to)",
        f"- Target stock: {POOL_FILL_CELL_TARGET} windows per cell, {total_target:,} in total. A "
        f"trainer's band (level ± {POOL_RATING_BAND}) spans {cells_per_band} cells, so about "
        f"{band_stock} windows: {band_stock // THREAT_CHECK_SIZE_MAX} sessions of the slider "
        f"maximum ({THREAT_CHECK_SIZE_MAX}) for a trainer who plays pool windows only",
        f"- Planned yield: {PLANNED_YIELD:.0%} of searched candidates become a window, one window "
        "per game at most",
        f"- Time to fill the whole grid: about {fill_minutes:.0f} minutes for one `fill_pool.py` "
        f"process ({FILL_WINDOWS_PER_MINUTE} windows a minute on the dev machine, 4 engines)",
        f"- Thinnest cell: {thinnest.low} to {thinnest.high} with {thinnest.candidates:,} "
        f"candidates, enough for {thinnest.windows_supported:,} windows",
        "- Cells that cannot reach the target: "
        + (", ".join(f"{c.low} to {c.high}" for c in short) if short else "none"),
        "",
        "| Cell (pinned Elo) | Candidates | Games | Windows supported | Target | Times the target |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    for cell in cells:
        ratio = cell.windows_supported / POOL_FILL_CELL_TARGET
        lines.append(
            f"| {cell.low} to {cell.high} | {cell.candidates:,} | {cell.games:,} | "
            f"{cell.windows_supported:,} | {POOL_FILL_CELL_TARGET} | {ratio:,.0f}x |"
        )
    return "\n".join(lines) + "\n"


async def fetch_rows(db: str) -> list[dict[str, Any]]:
    engine = create_async_engine(db_url_for_target(db), pool_size=1, max_overflow=0)
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SET TRANSACTION READ ONLY"))
            await conn.execute(text(f"SET LOCAL statement_timeout = {STATEMENT_TIMEOUT_MS}"))
            result = await conn.execute(text(_ROWS_SQL))
            return [dict(row._mapping) for row in result]
    finally:
        await engine.dispose()


def load_rows(path: Path) -> list[dict[str, Any]]:
    """Saved rows, plain or gzipped (the committed prod rows are `.json.gz`)."""
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(raw)


def save_rows(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    raw = json.dumps([dict(row) for row in rows], separators=(",", ":")).encode()
    path.write_bytes(gzip.compress(raw, mtime=0) if path.suffix == ".gz" else raw)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--db", choices=["dev", "prod"])
    source.add_argument(
        "--rows-json", type=Path, help="rows saved from an earlier run of the query"
    )
    parser.add_argument("--out", type=Path, help="write the report here instead of stdout")
    parser.add_argument("--save-rows", type=Path, help="save the queried rows as JSON")
    args = parser.parse_args(argv)
    if args.rows_json is not None:
        rows = load_rows(args.rows_json)
        label = f"saved rows ({args.rows_json.name})"
    else:
        rows = asyncio.run(fetch_rows(args.db))
        label = f"{args.db} database"
    if args.save_rows is not None:
        save_rows(args.save_rows, rows)
    report = render(supply_per_cell(rows), source=label)
    if args.out is None:
        print(report, end="")
    else:
        args.out.write_text(report)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
