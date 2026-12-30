"""A Threat Check question with colours swapped (Phase 282 D-10, G1; AC-4).

The grader must give a position and its mirror image the mirrored answer: the board turned top to
bottom with the colours swapped, every move turned with it. Used by `measure_rules.py --mirror`
(every recorded question) and by the grader's tests (the fixture). No engine and no recordings.
"""

from __future__ import annotations

from typing import Any

import chess

from app.services.threat_grader import ThreatVerdict

Item = dict[str, Any]


def mirror_uci(uci: str) -> str:
    move = chess.Move.from_uci(uci)
    return chess.Move(
        chess.square_mirror(move.from_square), chess.square_mirror(move.to_square), move.promotion
    ).uci()


def _mirror_line(line: dict[str, Any]) -> dict[str, Any]:
    return {
        "pv": [mirror_uci(uci) for uci in line["pv"]],
        "cp": None if line["cp"] is None else -line["cp"],
        "mate": None if line["mate"] is None else -line["mate"],
    }


def mirror_item(item: Item) -> Item:
    """The question with colours swapped: the board turned top to bottom, every move with it, and
    the white-POV scores negated. The material search is left out: the mirror gets a fresh one."""
    return {
        "id": f"{item['id']}/mirror",
        "fen": chess.Board(item["fen"]).mirror().fen(),
        "es_before": item["es_before"],
        "lines": [_mirror_line(line) for line in item["lines"]],
        "scores": [_mirror_line(line) for line in item.get("scores", [])],
        "scores_es_before": item.get("scores_es_before"),
        "defences": {
            mirror_uci(move): [_mirror_line(line) for line in lines]
            for move, lines in item.get("defences", {}).items()
        },
    }


def _mirrored(moves: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(mirror_uci(move) for move in moves)


def mirror_difference(verdict: ThreatVerdict, mirror: ThreatVerdict) -> str | None:
    """What differs between a verdict and the verdict of the mirrored question, None when the
    mirror got the mirrored answer: verdict, key and smaller threats in the same order, the reading
    of every line, completeness."""
    if verdict.verdict != mirror.verdict:
        return f"verdict {verdict.verdict} / {mirror.verdict}"
    if _mirrored(verdict.moves) != mirror.moves:
        return f"key {verdict.moves} / mirror {mirror.moves}"
    if _mirrored(verdict.smaller) != mirror.smaller:
        return f"smaller {verdict.smaller} / mirror {mirror.smaller}"
    if (verdict.complete, _mirrored(verdict.unconfirmed)) != (mirror.complete, mirror.unconfirmed):
        return f"complete {verdict.complete} / {mirror.complete}"
    if _mirrored(verdict.contested) != mirror.contested:
        return f"contested {verdict.contested} / mirror {mirror.contested}"
    kinds = [
        (mirror_uci(line.move), line.kind, line.delay, line.smaller, line.refuted, line.close)
        for line in verdict.lines
    ]
    if kinds != [
        (line.move, line.kind, line.delay, line.smaller, line.refuted, line.close)
        for line in mirror.lines
    ]:
        return "line kinds"
    return None
