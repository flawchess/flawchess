"""Sample anchor candidates for the Threat Check calibration (Phase 273 AC-3, step 2).

An anchor candidate is a stored flaw (`game_flaws`, both players) of the benchmark DB. The question
position P is the position before the flaw, the flaw's mover to move. Output items feed
`record_lines.py` (which grades P) and carry the stored data the engine-free prefilters read: the
facepalm inputs (D-27), the tagged allowed tactic, and the stored refutation line (the pv at
ply + 1) for the null-replay check. The game's moves up to P are kept so the lead-in questions of a
window can be rebuilt without the DB (`--leadins`).

Usage:
    uv run python scripts/threat_check/sample_anchors.py anchors OUT.json [--blunders N] [--mistakes N]
    uv run python scripts/threat_check/sample_anchors.py leadins RECORDED.json OUT.json [--max N]
"""

from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402
import chess.pgn  # noqa: E402
from sqlalchemy import text  # noqa: E402
from sqlalchemy.ext.asyncio import create_async_engine  # noqa: E402

from app.core.config import db_url_for_target  # noqa: E402

# Same floor as the seed measurement (temp/threat-check/threat_rate.py): no opening-theory plies.
MIN_PLY = 16
# Lead-in questions rebuilt per confirmed anchor: the longest window (D-20) minus the anchor.
LEADIN_QUESTIONS = 5
_SEVERITY_BLUNDER = 2
_SEVERITY_MISTAKE = 1
_SAMPLE_SALT = "tc273"

_QUERY = text(
    """
    select gf.game_id, gf.user_id, gf.ply, gf.severity, gf.is_miss, gf.material_loss,
           gf.material_missed, gf.allowed_tactic_motif, g.pgn, g.white_rating, g.black_rating,
           gp.pv as refutation_pv,
           (select array_agg(f2.ply) from game_flaws f2
             where f2.user_id = gf.user_id and f2.game_id = gf.game_id) as flaw_plies
    from game_flaws gf
    join games g on g.id = gf.game_id
    left join game_positions gp
      on gp.user_id = gf.user_id and gp.game_id = gf.game_id and gp.ply = gf.ply + 1
    where g.rated and not g.is_computer_game and g.initial_fen is null
      and g.time_control_bucket in ('blitz', 'rapid')
      and gf.ply >= :min_ply and gf.severity = :severity and gf.material_loss is not null
    order by md5(gf.game_id::text || '-' || gf.ply::text || :salt)
    limit :n
    """
)


def _item(row: Any) -> dict[str, Any] | None:
    game = chess.pgn.read_game(io.StringIO(row.pgn))
    if game is None:
        return None
    moves = [move.uci() for move in game.mainline_moves()]
    if row.ply >= len(moves):
        return None
    board = chess.Board()
    for uci in moves[: row.ply]:
        board.push_uci(uci)
    mover_white = row.ply % 2 == 0
    return {
        "id": f"anchor-{row.game_id}-{row.ply}",
        "fen": board.fen(),
        "game_id": row.game_id,
        "ply": row.ply,
        "severity": row.severity,
        "is_miss": row.is_miss,
        "material_loss": row.material_loss,
        "material_missed": row.material_missed,
        "allowed_tactic_motif": row.allowed_tactic_motif,
        "refutation_pv": row.refutation_pv,
        "played": moves[row.ply],
        "rating": row.white_rating if mover_white else row.black_rating,
        "moves": moves[: row.ply],
        "flaw_plies": sorted(row.flaw_plies or []),
    }


async def sample(blunders: int, mistakes: int) -> list[dict[str, Any]]:
    engine = create_async_engine(db_url_for_target("benchmark"))
    items: list[dict[str, Any]] = []
    try:
        async with engine.connect() as conn:
            for severity, n in ((_SEVERITY_BLUNDER, blunders), (_SEVERITY_MISTAKE, mistakes)):
                result = await conn.execute(
                    _QUERY, {"min_ply": MIN_PLY, "severity": severity, "n": n, "salt": _SAMPLE_SALT}
                )
                items.extend(item for row in result if (item := _item(row)) is not None)
    finally:
        await engine.dispose()
    return items


def leadins(recorded: list[dict[str, Any]], confirmed_ids: set[str]) -> list[dict[str, Any]]:
    """The positions of the LEADIN_QUESTIONS previous player moves before each confirmed anchor."""
    out: list[dict[str, Any]] = []
    for anchor in recorded:
        if anchor["id"] not in confirmed_ids:
            continue
        moves = anchor["moves"]
        for back in range(1, LEADIN_QUESTIONS + 1):
            ply = anchor["ply"] - 2 * back
            if ply < 0:
                break
            board = chess.Board()
            for uci in moves[:ply]:
                board.push_uci(uci)
            out.append(
                {
                    "id": f"{anchor['id']}-lead{back}",
                    "anchor_id": anchor["id"],
                    "back": back,
                    "fen": board.fen(),
                    "ply": ply,
                    "flawed": ply in anchor["flaw_plies"],
                }
            )
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="mode", required=True)
    anchors = sub.add_parser("anchors")
    anchors.add_argument("outfile", type=Path)
    anchors.add_argument("--blunders", type=int, default=600)
    anchors.add_argument("--mistakes", type=int, default=200)
    lead = sub.add_parser("leadins")
    lead.add_argument("recorded", type=Path)
    lead.add_argument("confirmed", type=Path, help="JSON list of confirmed anchor ids")
    lead.add_argument("outfile", type=Path)
    args = parser.parse_args()
    if args.mode == "anchors":
        items = asyncio.run(sample(args.blunders, args.mistakes))
    else:
        recorded = json.loads(args.recorded.read_text())
        confirmed = set(json.loads(args.confirmed.read_text()))
        items = leadins(recorded, confirmed)
    args.outfile.write_text(json.dumps(items) + "\n")
    print(f"{len(items)} items")


if __name__ == "__main__":
    main()
