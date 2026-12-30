"""Threat Check calibration report (Phase 273 AC-3, rules of D-55).

Grades RECORDED engine lines (`record_lines.py` output) and the RECORDED material search
(`record_material.py` output) with the pure core, under the registry rules and under named
variants, and writes `reports/threat-check/calibration-YYYY-MM-DD.md`: verdict shares, what the
threats are, the anchor hit rate under the engine-free prefilters, the always-"No threat" Score %
of simulated sessions and the owner's spot-check sample.

Usage (the 2026-12-05 report, from the committed recordings):
    D=reports/threat-check/data
    uv run python scripts/threat_check/calibrate.py \\
        --positions $D/seed_lines.json.gz --anchors $D/anchor_lines.json.gz \\
        --leadins $D/leadin_lines.json.gz --material $D/material_wins.json.gz \\
        --scores $D/move_scores.json.gz \\
        --fixture tests/fixtures/threat_check/grader_fixture.json \\
        --header $D/calibration-header-2026-12-05.md \\
        --out reports/threat-check/calibration-2026-12-05.md
"""

from __future__ import annotations

import argparse
import gzip
import json
import random
import sys
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402

from app.services.line_material import quiet_best_line_facts  # noqa: E402
from app.services.threat_check_rules import (  # noqa: E402
    ANCHOR_REPLAY_MIN_MATERIAL,
    MATERIAL_SEARCH_NODE_CAP,
    NO_THREAT_POINTS,
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_LINE_DEPTH,
    THREAT_MIN_MATERIAL,
    THREAT_POINTS,
    UNCLEAR_POINTS,
    WINDOW_MAX_QUESTIONS,
    WINDOW_MIN_QUESTIONS,
)
from app.services import threat_grader  # noqa: E402
from app.services.threat_grader import (  # noqa: E402
    DEFAULT_RULES,
    EngineLine,
    GradedLine,
    GraderRules,
    ThreatVerdict,
    classify_threat,
    null_move_board,
)
from app.services.threat_material import ForcedOutcome, MaterialSearch, win_from_json  # noqa: E402

Item = dict[str, Any]

# Rule variants the report grades the same recordings under (AC-3). The material search is recorded
# once at the registry depth and from one pawn, so a variant may only raise `min_material`.
MATERIAL_ONLY = replace(DEFAULT_RULES, standout_es_margin=None)
ENGINE_ONLY = replace(DEFAULT_RULES, min_material=None)
# Each "before" has the later rules off as well: rule round 10 came after round 7 (rounds 8 and 9
# changed no key), round 7 after round 6, round 6 after
# round 5 (Phase 282 D-10), that after D-73, D-73 after D-72, D-72 after D-70, D-70 after D-69.
# Rule round 10 (2026-12-30): the Disagree reports 5, 10, 17 and 22.
BEFORE_ROUND_10 = replace(DEFAULT_RULES, close_win_margin=None, small_win_needs_proof=False)
# Rule round 7 (2026-12-20): pins in the capture count.
BEFORE_ROUND_7 = replace(BEFORE_ROUND_10, exchange_pins=False)
# Rule round 6 (Phase 282 D-45, D-46): the engine's veto, and a bigger win is no delay.
BEFORE_ROUND_6 = replace(
    BEFORE_ROUND_7,
    veto_cost=None,
    veto_smaller=False,
    bigger_win_no_delay=False,
)
BEFORE_ROUND_5 = replace(
    BEFORE_ROUND_6, symmetric_order=False, confirm_cap_incomplete=False, mate_sets_tier=False
)
BEFORE_D73 = replace(
    BEFORE_ROUND_5,
    parry_a_move_later=False,
    trade_reads_line=False,
    parry_any_capture=False,
    delay_of_a_delay=False,
)
BEFORE_D72 = replace(BEFORE_D73, trade_first_delay=False, confirm_search_wins=False)
VARIANTS: dict[str, GraderRules] = {
    "D-55 to D-73 and rule rounds 5 to 10 (registry): material test or engine test": DEFAULT_RULES,
    "material test only": MATERIAL_ONLY,
    "engine test only": ENGINE_ONLY,
    "material test from 2 points": replace(DEFAULT_RULES, min_material=2),
    "no material tier (D-55 before D-62)": replace(DEFAULT_RULES, material_tier_margin=None),
    "no parry test (before D-65)": replace(DEFAULT_RULES, parry_test=False),
    "no delay test (before D-67)": replace(DEFAULT_RULES, delay_test=False),
    "before rule round 10 (Disagree reports)": BEFORE_ROUND_10,
    "before rule round 7 (pins in the capture count)": BEFORE_ROUND_7,
    "before rule round 6 (Phase 282: engine veto, a bigger win is no delay)": BEFORE_ROUND_6,
    "before rule round 5 (Phase 282: move order, confirmation cap, mate tier)": BEFORE_ROUND_5,
    "before D-73 (overlay review round 4)": BEFORE_D73,
    "before D-72 (no trade-first delay, no deeper confirmation)": BEFORE_D72,
    "before D-70 (no paying captures)": replace(BEFORE_D72, paying_captures=False),
    "before D-69 (overlay review)": replace(
        BEFORE_D72,
        paying_captures=False,
        delay_exempt_needs_cost=False,
        same_pieces_outrank=False,
        capture_plain_bar=False,
        parry_forced=False,
    ),
    "stand-out margin 0.10": replace(DEFAULT_RULES, standout_es_margin=0.10),
    "stand-out margin 0.20": replace(DEFAULT_RULES, standout_es_margin=0.20),
    "threat ES drop 0.12": replace(DEFAULT_RULES, threat_es_drop=0.12),
    "threat ES drop 0.20": replace(DEFAULT_RULES, threat_es_drop=0.20),
}

# D-39: questions per window. D-58: every window is anchored.
WINDOW_LENGTHS: tuple[int, ...] = tuple(range(WINDOW_MIN_QUESTIONS, WINDOW_MAX_QUESTIONS + 1))
SIMULATED_WINDOWS = 20_000
_SIM_SEED = 273
_RATING_BANDS: tuple[int, ...] = (800, 1200, 1600, 2000)
_LICHESS = "https://lichess.org/analysis/standard/"


# ---------------------------------------------------------------------------
# Grading helpers
# ---------------------------------------------------------------------------


def _to_lines(recorded_lines: Iterable[dict[str, Any]]) -> list[EngineLine]:
    return [EngineLine(tuple(line["pv"]), line["cp"], line["mate"]) for line in recorded_lines]


def engine_lines(item: Item) -> list[EngineLine]:
    return _to_lines(item["lines"])


def in_engine_lines(item: Item, line: GradedLine) -> bool:
    """Whether the null-move MultiPV search held the move. Its `gain` no longer tells: a move the
    veto scored on its own has one too (Phase 282 D-45)."""
    return any(recorded_line["pv"][:1] == [line.move] for recorded_line in item["lines"])


# What the engine's veto reads, by item id (`record_scores.py`, Phase 282 D-45, D-48), set by `main`:
# the scores of single moves (`scores`), the player's ES searched as deep (`scores_es_before`), and
# the player's best defences to a contested pawn win (`defences`, rule round 10).
# An item without an entry needs none under the registry.
_SCORES: dict[str, dict[str, Any]] = {}


def with_scores(item: Item) -> Item:
    """The item with its recorded scores. A fixture entry carries its own."""
    own = "scores" in item or "defences" in item
    return item if own else {**item, **_SCORES.get(item["id"], {})}


def move_scores(item: Item) -> list[EngineLine]:
    return _to_lines(item.get("scores", []))


def move_defences(item: Item) -> dict[str, list[EngineLine]]:
    return {move: _to_lines(lines) for move, lines in item.get("defences", {}).items()}


_GRADE_CACHE: dict[tuple[str, GraderRules], ThreatVerdict] = {}
# The recorded material search by item id (`record_material.py`), set by `main`.
_MATERIAL: dict[str, dict[str, Any]] = {}


# D-72 confirms a search-only win with a material search of its own (up to a second per win).
# Every variant asks for the same ones, so the grader's search is kept by position for the run.
_WON_BACK: dict[tuple[str, int, int, int, bool], ForcedOutcome] = {}
_search_forces_win = threat_grader.forces_win


def _kept_forces_win(
    board: chess.Board,
    *,
    depth: int = THREAT_LINE_DEPTH,
    min_material: int = THREAT_MIN_MATERIAL,
    node_cap: int = MATERIAL_SEARCH_NODE_CAP,
    symmetric_order: bool = True,
) -> ForcedOutcome:
    key = (board.epd(), depth, min_material, node_cap, symmetric_order)
    if key not in _WON_BACK:
        _WON_BACK[key] = _search_forces_win(
            board,
            depth=depth,
            min_material=min_material,
            node_cap=node_cap,
            symmetric_order=symmetric_order,
        )
    return _WON_BACK[key]


# ty reads each function as a type of its own; the wrapper has the signature of the original.
threat_grader.forces_win = _kept_forces_win  # ty: ignore[invalid-assignment]

# Rule round 5 (Phase 282 D-10): the material search of the rules before it tried equal moves in
# the move generator's order, so its recording is a file of its own, made on demand
# (`record_material.py --generation-order`) and set by `measure_rules.py --material-before`.
_MATERIAL_BEFORE: dict[str, dict[str, Any]] = {}


def material_search(item: Item, rules: GraderRules) -> MaterialSearch:
    """The recorded material search, narrowed to the variant's material bar. A fixture entry
    carries its own recording (`material`)."""
    entry = item.get("material") or _MATERIAL[item["id"]]
    if not rules.symmetric_order and item["id"] in _MATERIAL_BEFORE:
        entry = _MATERIAL_BEFORE[item["id"]]
    floor = rules.min_material
    wins = tuple(
        win_from_json(w)
        for w in entry["wins"]
        if floor is not None and (w["mate_ply"] is not None or w["material"] >= floor)
    )
    return MaterialSearch(wins=wins, complete=entry["complete"], nodes=entry["nodes"])


def _grade_with_recorded_scores(item: Item, rules: GraderRules) -> ThreatVerdict:
    """`threat_search.grade_with_veto` on the recording: only the scores the variant asks for are
    used. A move it asks for that has none stays unchecked (`ThreatVerdict.unscored`)."""
    item = with_scores(item)
    board = chess.Board(item["fen"])
    material = material_search(item, rules)
    recorded_scores = {line.pv[0]: line for line in move_scores(item)}
    used: dict[str, EngineLine] = {}
    while True:
        verdict = classify_threat(
            board,
            item["es_before"],
            engine_lines(item),
            rules,
            material,
            tuple(used.values()),
            item.get("scores_es_before"),
            move_defences(item),
        )
        found = {
            move: recorded_scores[move]
            for move in verdict.unscored
            if move in recorded_scores and move not in used
        }
        if not found:
            return verdict
        used |= found


def grade(item: Item, rules: GraderRules = DEFAULT_RULES) -> ThreatVerdict:
    key = (item["id"], rules)
    if key not in _GRADE_CACHE:
        _GRADE_CACHE[key] = _grade_with_recorded_scores(item, rules)
    return _GRADE_CACHE[key]


def recorded(item: Item) -> bool:
    """Recorded under the wider band of the first calibration (0.10 to 0.90), search complete."""
    return "lines" in item and (item.get("material") or _MATERIAL[item["id"]])["complete"]


def is_asked(item: Item) -> bool:
    """A question under the registry: recorded and inside the eligibility band (D-56)."""
    return recorded(item) and QUESTION_ES_LOW <= item["es_before"] <= QUESTION_ES_HIGH


def asked(items: Iterable[Item]) -> list[Item]:
    return [item for item in items if is_asked(item)]


def pct(part: int | float, whole: int | float) -> str:
    return "n/a" if not whole else f"{100 * part / whole:.1f}%"


def san_line(board: chess.Board, pv: Sequence[str], plies: int = 6) -> str:
    null_board = null_move_board(board)
    out: list[str] = []
    for uci in pv[:plies]:
        move = chess.Move.from_uci(uci)
        if move not in null_board.legal_moves:
            break
        out.append(null_board.san(move))
        null_board.push(move)
    return " ".join(out)


def san_move(board: chess.Board, uci: str) -> str:
    return san_line(board, (uci,), 1)


# ---------------------------------------------------------------------------
# Section: verdict shares
# ---------------------------------------------------------------------------


def share_row(label: str, verdicts: Sequence[str]) -> str:
    counts = Counter(verdicts)
    n = len(verdicts)
    return (
        f"| {label} | {n} | {pct(counts['threat'], n)} | {pct(counts['unclear'], n)} "
        f"| {pct(counts['none'], n)} |"
    )


def section_shares(positions: list[Item], wider: list[Item]) -> list[str]:
    out = [
        "## 1. Verdict shares (random positions)",
        "",
        f"{len(positions)} questions from the seed's sample (benchmark DB, rated blitz / rapid, ply >= 16,",
        "in-check and out-of-band positions dropped), searched on this machine through the production",
        "search path. The same recordings are graded under each rule variant.",
        "",
        "| Rules | n | threat | unclear | none |",
        "|---|---|---|---|---|",
    ]
    for label, rules in VARIANTS.items():
        out.append(share_row(label, [grade(item, rules).verdict for item in positions]))
    out.append(
        share_row(
            "D-55 on the wider band of the first calibration (0.10 to 0.90)",
            [grade(item).verdict for item in wider],
        )
    )
    out += [
        "",
        "Registry rules by rating band of the responding player and after an opponent capture:",
        "",
    ]
    out += ["| Group | n | threat | unclear | none |", "|---|---|---|---|---|"]
    verdicts = {item["id"]: grade(item).verdict for item in positions}
    for band in _RATING_BANDS:
        group = [verdicts[i["id"]] for i in positions if i["bucket"] == band]
        out.append(share_row(f"band {band}", group))
    out.append(
        share_row(
            "right after a capture", [verdicts[i["id"]] for i in positions if i["last_capture"]]
        )
    )
    out.append(
        share_row(
            "not after a capture", [verdicts[i["id"]] for i in positions if not i["last_capture"]]
        )
    )
    return out + [""]


# ---------------------------------------------------------------------------
# Section: what the threats are
# ---------------------------------------------------------------------------


def threat_kind(board: chess.Board, line: GradedLine) -> str:
    null_board = null_move_board(board)
    move = chess.Move.from_uci(line.move)
    if line.mate_ply is not None and line.mate_ply <= THREAT_LINE_DEPTH:
        return "mate within 4 plies"
    if null_board.gives_check(move):
        return "check"
    if not null_board.is_capture(move):
        return "quiet move"
    defended = null_board.is_attacked_by(board.turn, move.to_square)
    if not defended:
        return "takes an undefended piece"
    victim = null_board.piece_type_at(move.to_square)
    mover = null_board.piece_type_at(move.from_square)
    if victim is not None and mover is not None and victim > mover:
        return "takes a defended bigger piece"
    return "other capture"


def threat_path(verdict: ThreatVerdict, item: Item) -> str:
    """Which test makes the question a threat."""
    forced = any(line.forced for line in verdict.lines)
    by_engine = any(line.kind == "threat" and not line.forced for line in verdict.lines)
    if forced and by_engine:
        return "both tests (different moves)"
    return "material test only" if forced else "engine test only"


def section_threats(positions: list[Item]) -> list[str]:
    kinds: Counter[str] = Counter()
    paths: Counter[str] = Counter()
    multi = outside = threats = 0
    for item in positions:
        verdict = grade(item)
        if verdict.verdict != "threat":
            continue
        threats += 1
        board = chess.Board(item["fen"])
        best = next(line for line in verdict.lines if line.kind == "threat")
        kinds[threat_kind(board, best)] += 1
        paths[threat_path(verdict, item)] += 1
        multi += len(verdict.moves) > 1
        outside += any(
            line.kind == "threat" and not in_engine_lines(item, line) for line in verdict.lines
        )
    out = [
        "## 2. What the threats are (registry rules)",
        "",
        f"{threats} threat positions. Kind of the best-ranked threat move:",
        "",
        "| Kind | share |",
        "|---|---|",
    ]
    out += [f"| {kind} | {pct(n, threats)} |" for kind, n in kinds.most_common()]
    out += ["", "| Test that finds the threat | share |", "|---|---|"]
    out += [f"| {path} | {pct(n, threats)} |" for path, n in paths.most_common()]
    out += [
        "",
        f"- Multi-answer threats (2+ accepted arrows): {multi} ({pct(multi, threats)}).",
        f"- A forced win outside the engine's four lines: {outside} ({pct(outside, threats)}).",
        "",
    ]
    return out


# ---------------------------------------------------------------------------
# Section: anchors
# ---------------------------------------------------------------------------


def allowed_loss_type(item: Item) -> bool:
    """Facepalm type 'allowed loss': loss > 0 and loss >= missed (the type rule)."""
    loss = item.get("material_loss")
    missed = item.get("material_missed") or 0.0
    return loss is not None and loss > 0 and loss >= missed


def d27_filter(item: Item) -> bool:
    return (
        allowed_loss_type(item) and (item.get("material_loss") or 0.0) >= ANCHOR_REPLAY_MIN_MATERIAL
    )


def tagged_filter(item: Item) -> bool:
    return item.get("allowed_tactic_motif") is not None


def null_replay_filter(item: Item) -> bool:
    """The stored refutation replayed with the player passing still wins (engine-free)."""
    pv = item.get("refutation_pv")
    if not pv:
        return False
    board = chess.Board(item["fen"])
    if board.is_check():
        return False
    null_board = null_move_board(board)
    first = chess.Move.from_uci(pv.split(" ")[0])
    if first not in null_board.legal_moves:
        return False
    facts = quiet_best_line_facts(null_board, pv, desperado_exclusion=False)
    material = facts.material_at(THREAT_LINE_DEPTH)
    mate = facts.opponent_mate_ply
    return (material is not None and material >= ANCHOR_REPLAY_MIN_MATERIAL) or (
        mate is not None and mate <= THREAT_LINE_DEPTH
    )


FILTERS: dict[str, Callable[[Item], bool]] = {
    "none (every blunder)": lambda item: True,
    "D-27: allowed-loss type, material_loss >= 2": d27_filter,
    "allowed-loss type only": allowed_loss_type,
    "tagged allowed tactic": tagged_filter,
    "null replay of the stored refutation": null_replay_filter,
    "null replay AND D-27": lambda item: null_replay_filter(item) and d27_filter(item),
    "null replay OR D-27": lambda item: null_replay_filter(item) or d27_filter(item),
}


def confirmed(item: Item) -> bool:
    return is_asked(item) and grade(item).verdict == "threat"


def executed(item: Item) -> bool:
    """Confirmed, and the game's punishing reply (refutation first move) is an accepted arrow."""
    pv = item.get("refutation_pv")
    return confirmed(item) and bool(pv) and pv.split(" ")[0] in grade(item).moves


def section_anchors(anchors: list[Item]) -> list[str]:
    total = len(anchors)
    eligible = asked(anchors)
    skips = Counter(
        item.get("skip") or ("band" if recorded(item) else "node cap")
        for item in anchors
        if not is_asked(item)
    )
    verdicts = Counter(grade(item).verdict for item in eligible)
    n_conf = verdicts["threat"]
    n_exe = sum(executed(item) for item in anchors)
    out = [
        "## 3. Anchor hit rate (real blunders)",
        "",
        f"{total} blunders (`game_flaws.severity = 2`, both players, rated blitz / rapid, ply >= 16, "
        "facepalm inputs scored) sampled from the benchmark DB. The question position is the position",
        "before the blunder. Skipped (no question): "
        + ", ".join(f"{k} {v}" for k, v in skips.items())
        + f". Of {len(eligible)} asked: threat {verdicts['threat']}, unclear {verdicts['unclear']},"
        f" none {verdicts['none']}.",
        "",
        "An anchor confirms when the verdict is threat. 'Executed' also requires the game's punishing",
        "reply (first move of the stored refutation) to be an accepted arrow.",
        "",
        "| Prefilter (engine-free) | pass | confirmed among passing | recall of confirmed |"
        " searches per confirmed | executed among passing | recall of executed |"
        " searches per executed |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for label, keep in FILTERS.items():
        passing = [item for item in anchors if keep(item)]
        conf = sum(confirmed(item) for item in passing)
        exe = sum(executed(item) for item in passing)
        # The production path reads the anchor's ES from stored evals (D-22), so a candidate costs
        # one search: the null-move MultiPV.
        per_conf = f"{len(passing) / conf:.1f}" if conf else "n/a"
        per_exe = f"{len(passing) / exe:.1f}" if exe else "n/a"
        out.append(
            f"| {label} | {len(passing)} | {pct(conf, len(passing))} | {pct(conf, n_conf)} "
            f"| {per_conf} | {pct(exe, len(passing))} | {pct(exe, n_exe)} | {per_exe} |"
        )
    by_band: list[str] = []
    for band in _RATING_BANDS:
        group = [i for i in anchors if band <= i["rating"] < band + 400]
        conf = sum(confirmed(i) for i in group)
        by_band.append(f"{band}: {pct(conf, len(group))} of {len(group)}")
    out += ["", "Confirm rate by rating band (no prefilter): " + "; ".join(by_band) + ".", ""]
    return out


# ---------------------------------------------------------------------------
# Section: always-"No threat" Score %
# ---------------------------------------------------------------------------


def question_points(verdict: str) -> int:
    if verdict == "threat":
        return THREAT_POINTS
    return UNCLEAR_POINTS if verdict == "unclear" else NO_THREAT_POINTS


def anchored_window(anchor: Item, leads: list[Item], length: int) -> list[str] | None:
    """The last `length` questions ending at the anchor: lead questions back from the anchor while
    the player's game move was not flawed (D-06), in-check / out-of-band positions played through
    without a question (D-18). None when the game has too few questions."""
    questions = ["threat"]
    for lead in sorted(leads, key=lambda q: q["back"]):
        if len(questions) == length:
            break
        if lead["flawed"]:
            return None
        if is_asked(lead):
            questions.insert(0, grade(lead).verdict)
    return questions if len(questions) == length else None


def always_no_threat(questions: Sequence[str]) -> tuple[int, int]:
    """(points, possible) for a player who answers "No threat" to everything (D-12, D-16)."""
    possible = sum(question_points(v) for v in questions)
    points = 0
    for verdict in questions:
        if verdict == "threat":
            break
        points += question_points(verdict)
    return points, possible


@dataclass(frozen=True)
class ScoreSim:
    anchors: int
    built: int
    points: int
    possible: int
    early_end: int
    unclear_q: int
    total_q: int


def simulate(anchor_pool: list[Item], by_anchor: dict[str, list[Item]]) -> ScoreSim:
    """Always-"No threat" over SIMULATED_WINDOWS drawn anchored windows."""
    rng = random.Random(_SIM_SEED)
    points = possible = built = early_end = 0
    unclear_q = total_q = 0
    for _ in range(SIMULATED_WINDOWS):
        anchor = rng.choice(anchor_pool)
        window = anchored_window(anchor, by_anchor[anchor["id"]], rng.choice(WINDOW_LENGTHS))
        if window is None:
            continue
        built += 1
        got, of = always_no_threat(window)
        points += got
        possible += of
        early_end += "threat" in window[:-1]
        unclear_q += window.count("unclear")
        total_q += len(window)
    return ScoreSim(len(anchor_pool), built, points, possible, early_end, unclear_q, total_q)


def section_score(anchors: list[Item], leadins: list[Item]) -> list[str]:
    by_anchor: dict[str, list[Item]] = {}
    for lead in leadins:
        by_anchor.setdefault(lead["anchor_id"], []).append(lead)
    pools = {
        "confirmed": [a for a in anchors if confirmed(a) and a["id"] in by_anchor],
        "executed": [a for a in anchors if executed(a) and a["id"] in by_anchor],
    }
    sims = {name: simulate(pool, by_anchor) for name, pool in pools.items()}
    rows = [
        f"| {name} | {sim.anchors} | {sim.built:,} | **{pct(sim.points, sim.possible)}** "
        f"| {pct(sim.early_end, sim.built)} | {pct(sim.unclear_q, sim.total_q)} |"
        for name, sim in sims.items()
    ]
    return [
        '## 4. Always-"No threat" Score % (D-06, D-12, D-16, D-58)',
        "",
        f"{SIMULATED_WINDOWS:,} simulated windows of {WINDOW_LENGTHS[0]} to {WINDOW_LENGTHS[-1]} questions"
        " (D-39), each built back from a random anchor with its",
        "real lead-in questions (graded the same way). A draw whose game has a flawed player move or",
        "too few questions in reach is dropped and not replaced.",
        "",
        '| Anchor definition | anchors | anchored windows built | always "No threat" Score % |'
        " anchored windows with an earlier threat | unclear share of their questions |",
        "|---|---|---|---|---|---|",
        *rows,
        "",
        "An earlier threat is one the player handled in the game (otherwise it would have been the",
        'anchor); a "No threat" guesser loses the window there. '
        f"{pct(sims['confirmed'].built, SIMULATED_WINDOWS)} of anchored draws found a long enough clean",
        "stretch; the window builder of step 3 retries with another anchor instead.",
        "",
    ]


# ---------------------------------------------------------------------------
# Section: spot-check sample
# ---------------------------------------------------------------------------


def link(fen: str, color: chess.Color) -> str:
    side = "white" if color == chess.WHITE else "black"
    return f"{_LICHESS}{fen.replace(' ', '_')}?color={side}"


def describe(item: Item, heading: str) -> list[str]:
    board = chess.Board(item["fen"])
    verdict = grade(item)
    player = "White" if board.turn == chess.WHITE else "Black"
    key = ", ".join(san_move(board, m) for m in verdict.moves) or "-"
    out = [
        f"### {heading} `{item['id']}`",
        "",
        f"{player} to move, ES {item['es_before']:.2f}. [Position]({link(item['fen'], board.turn)}) ·"
        f" [If {player} passes]({link(null_move_board(board).fen(), board.turn)})",
        "",
        f"**Verdict: {verdict.verdict}**, key: {key}",
        "",
        "| line | cost (ES) | forced | kind |",
        "|---|---|---|---|",
    ]
    for line in verdict.lines:
        cost = "not an engine line" if line.gain is None else f"{line.gain:.3f}"
        out.append(f"| {san_line(board, line.pv)} | {cost} | {forced_text(line)} | {line.kind} |")
    if item.get("played"):
        out.append(
            f"\nIn the game: {player} played {board.san(chess.Move.from_uci(item['played']))}."
        )
    return out + ["", "Label: ", ""]


def forced_text(line: GradedLine) -> str:
    if not line.forced:
        return "-"
    return "mate" if line.mate_ply is not None else f"+{line.material}"


@dataclass(frozen=True)
class SampleSpec:
    heading: str
    pick: Callable[[Item], bool]
    count: int


def _threat_lines(item: Item) -> list[GradedLine]:
    return [line for line in grade(item).lines if line.kind == "threat"]


def _is_forced(line: GradedLine) -> bool:
    return line.forced


def _material_threat(item: Item, *, capture: bool) -> bool:
    """A threat by the material test alone whose best-ranked move is (not) a capture."""
    lines = _threat_lines(item)
    if not lines or not all(_is_forced(line) for line in lines):
        return False
    null_board = null_move_board(chess.Board(item["fen"]))
    return null_board.is_capture(chess.Move.from_uci(lines[0].move)) == capture


def _outside_engine_lines(item: Item) -> bool:
    lines = _threat_lines(item)
    return bool(lines) and not any(in_engine_lines(item, line) for line in lines)


def _engine_threat(item: Item) -> bool:
    lines = _threat_lines(item)
    return bool(lines) and not any(_is_forced(line) for line in lines)


SAMPLE: tuple[SampleSpec, ...] = (
    SampleSpec("Threat, engine test only", _engine_threat, 6),
    SampleSpec("Threat, material test, capture", lambda i: _material_threat(i, capture=True), 3),
    SampleSpec(
        "Threat, material test, quiet move", lambda i: _material_threat(i, capture=False), 3
    ),
    SampleSpec("Threat, forced win outside the engine's lines", _outside_engine_lines, 3),
    SampleSpec("Unclear", lambda i: grade(i).verdict == "unclear", 4),
    SampleSpec("None", lambda i: grade(i).verdict == "none" and not i["last_capture"], 3),
    SampleSpec(
        "None right after a capture", lambda i: grade(i).verdict == "none" and i["last_capture"], 2
    ),
)


def section_sample(positions: list[Item], anchors: list[Item], crafted: list[Item]) -> list[str]:
    rng = random.Random(_SIM_SEED)
    pool = positions[:]
    rng.shuffle(pool)
    used: set[str] = set()
    out = [
        "## 5. Spot-check sample",
        "",
        "Arrows and lines are in SAN from the position after the player passes (the opponent to",
        "move again). 'cost' is the player's ES in the position minus the ES at the end of the engine",
        "line; 'forced' is the material the opponent wins by the material test (the move plus three",
        "plies, captures played out). A forced win outside the engine's lines shows the material",
        "search's own line. Both lichess links open the board from the player's side. Label each",
        "position `t <move>`, `n` or `u`, with a note after `#`.",
        "",
    ]
    for spec in SAMPLE:
        picked = [i for i in pool if i["id"] not in used and spec.pick(i)][: spec.count]
        for item in picked:
            used.add(item["id"])
            out += describe(item, spec.heading)
    for item in crafted:
        out += describe(item, "Crafted (fixture)")
        out.insert(len(out) - 2, f"Note: {item['note']}\n")
    anchor_pool = [a for a in anchors if confirmed(a)]
    rng.shuffle(anchor_pool)
    for item in anchor_pool[:3]:
        out += describe(item, "Confirmed anchor (real blunder)")
    rejected = [a for a in asked(anchors) if not confirmed(a)]
    rng.shuffle(rejected)
    for item in rejected[:2]:
        out += describe(item, "Rejected anchor candidate")
    return out


# ---------------------------------------------------------------------------
# Report
# ---------------------------------------------------------------------------


def load(path: Path | None) -> list[Item]:
    """A recorded JSON list, plain or gzipped (the committed recordings are `.json.gz`)."""
    if path is None:
        return []
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(raw)


def load_scores(path: Path) -> dict[str, dict[str, Any]]:
    return json.loads(gzip.decompress(path.read_bytes()))


def load_material(path: Path) -> dict[str, dict[str, Any]]:
    raw = gzip.decompress(path.read_bytes()) if path.suffix == ".gz" else path.read_bytes()
    return json.loads(raw)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--positions", type=Path, required=True)
    parser.add_argument("--anchors", type=Path)
    parser.add_argument("--leadins", type=Path)
    parser.add_argument("--material", type=Path, required=True, help="record_material.py output")
    parser.add_argument(
        "--scores", type=Path, required=True, help="record_scores.py output (the engine's veto)"
    )
    parser.add_argument(
        "--fixture", type=Path, help="grader fixture; its crafted entries join the sample"
    )
    parser.add_argument("--header", type=Path, help="hand-written intro and decisions to prepend")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    _MATERIAL.update(load_material(args.material))
    _SCORES.update(load_scores(args.scores))
    seeds = load(args.positions)
    positions = asked(seeds)
    anchors = load(args.anchors)
    leadins = load(args.leadins)
    lines: list[str] = []
    if args.header:
        lines.append(args.header.read_text().rstrip() + "\n")
    lines += section_shares(positions, [item for item in seeds if recorded(item)])
    lines += section_threats(positions)
    if anchors:
        lines += section_anchors(anchors)
    if anchors and leadins:
        lines += section_score(anchors, leadins)
    crafted: list[Item] = []
    if args.fixture:
        entries = json.loads(args.fixture.read_text())["entries"]
        crafted = [e for e in entries if "crafted" in e["tags"]]
    lines += section_sample(positions, anchors, crafted)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("\n".join(lines).rstrip() + "\n")
    print(f"Wrote {args.out}")


if __name__ == "__main__":
    main()
