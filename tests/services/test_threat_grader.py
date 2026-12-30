"""Threat Check grader core (Phase 273 AC-1, rules of D-55): the committed fixture, the material
search, the static exchange of the parry test (D-65), the delay test (D-67), the threshold
boundaries, and rule round 5 (Phase 282 D-10, AC-4: colour symmetry, the confirmation's node cap,
the mate tier), round 6 (D-45, D-46: the engine's veto, a bigger win is no delay) and round 10
(the Disagree reports 5, 10, 17 and 22).

The fixture holds recorded engine lines (engine evals differ between machines) and the recorded
material search, so these tests never run an engine.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import Sequence
from dataclasses import replace
from pathlib import Path
from typing import Any

import chess
import pytest

from app.services import threat_search
from app.services.engine import PvLine
from app.services.eval_utils import eval_cp_to_expected_score
from app.services.threat_check_rules import (
    FORCED_LOSS_DEFENCES,
    HELD_STAYS_ES_MARGIN,
    QUESTION_ES_HIGH,
    QUESTION_ES_LOW,
    THREAT_ES_DROP,
    THREAT_MATERIAL_TIER_MARGIN,
    THREAT_SEARCH_MULTIPV,
    THREAT_SEARCH_NODES,
    THREAT_STANDOUT_ES_MARGIN,
    THREAT_VETO_COST,
    THREAT_VETO_NODES,
)
from app.services.threat_grader import (
    _is_held,
    _strongest_held,
    DEFAULT_RULES,
    EngineLine,
    GradedLine,
    GraderRules,
    ThreatVerdict,
    capture_targets,
    capture_threats,
    classify_threat,
    grade_line,
    null_move_board,
    player_es,
    question_eligible,
)
from app.services.threat_material import (
    ForcedWin,
    MaterialSearch,
    line_captures,
    capture_gain,
    capture_move_gain,
    forced_wins,
    forces_win,
    win_from_json,
    win_json,
)
from scripts.threat_check.mirror import mirror_difference, mirror_item, mirror_uci

_FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "threat_check" / "grader_fixture.json"
_ENTRIES: list[dict[str, Any]] = json.loads(_FIXTURE.read_text())["entries"]

# AC-1: the fixture must cover each of these (tags in the fixture file).
_REQUIRED_TAGS = (
    "threat",
    "unclear",
    "none",
    "mate",
    "multi-answer",
    "pending-recapture",
    "predates-last-move",
    "pawn-takes-piece",
    "pawn-takes-pawn",
    "recaptured-pawn",
    "one-pawn",
    "quiet-first-move",
    "discovered-double-attack",
    "after-capture",
    "engine-standout",
    "capture-unguards",
    "capture-unconfirmed",
    "outside-engine-lines",
    "own-move-needed",
    "costly-no-standout",
    "defender-sacrifice",
    "rider",
    "standout-below-forced-win",
    "parry",
    "own-capture-kept",
    "spot-check",
    "delay",
    "delay-stands-out",
    "trade-first",
    "paying-capture",
    "smaller",
    "mate-tier",
    "slower-mate",
    "engine-veto",
    "bigger-win",
    "smaller-veto",
    "close-win",
    "held-pawn",
)
_MIN_ENTRIES = 30
# The material search is re-run only on entries this cheap (about a second each at most); the
# recording covers the rest.
_RERUN_MAX_NODES = 25_000

# A tiny margin around a threshold, far below any engine-derived difference.
_EPS = 1e-9
_NO_WINS = MaterialSearch(wins=(), complete=True, nodes=0)
# The rule tests below grade `_FEN` with a made-up material search, one rule at a time. The board
# itself holds a paying capture (axb4), which D-70 would put in every key, so they grade without it;
# the paying-capture rule has its own tests. Nor is a made-up win in any engine line (rule round 10).
_MADE_UP_WINS = replace(DEFAULT_RULES, paying_captures=False, small_win_needs_proof=False)


def _lines(entry: dict[str, Any]) -> list[EngineLine]:
    return [EngineLine(tuple(line["pv"]), line["cp"], line["mate"]) for line in entry["lines"]]


def _scores(entry: dict[str, Any]) -> list[EngineLine]:
    """D-45: the engine's recorded score of each key move only the material side found."""
    return [
        EngineLine(tuple(line["pv"]), line["cp"], line["mate"]) for line in entry.get("scores", [])
    ]


def _defences(entry: dict[str, Any]) -> dict[str, list[EngineLine]]:
    """Rule round 10: the engine's recorded best replies to each contested pawn win."""
    return {
        move: [EngineLine(tuple(line["pv"]), line["cp"], line["mate"]) for line in lines]
        for move, lines in entry.get("defences", {}).items()
    }


def _recorded_material(entry: dict[str, Any]) -> MaterialSearch:
    recorded = entry["material"]
    wins = tuple(win_from_json(win) for win in recorded["wins"])
    return MaterialSearch(wins=wins, complete=recorded["complete"], nodes=recorded["nodes"])


@pytest.mark.parametrize("entry", _ENTRIES, ids=[e["id"] for e in _ENTRIES])
def test_fixture_verdict(entry: dict[str, Any]) -> None:
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
        scores=_scores(entry),
        scores_es_before=entry.get("scores_es_before"),
        defences=_defences(entry),
    )
    # D-45: the recording covers every move the veto asks for (`record_scores.py --fixture`), and
    # the defences to every contested pawn win (rule round 10).
    assert verdict.unscored == ()
    assert verdict.contested == ()
    assert verdict.verdict == entry["expected"]["verdict"]
    assert sorted(verdict.moves) == entry["expected"]["moves"]
    # D-70: the paying captures below the material tier (drawn translucent on the analysis board).
    assert sorted(verdict.smaller) == entry["expected"].get("smaller", [])
    # Rule round 10: the wins about as strong as the key (points for the arrow, never drawn).
    close = sorted(line.move for line in verdict.lines if line.close)
    assert close == entry["expected"].get("close", [])


# Rule round 7: the rules as they were before it (the capture count blind to pins).
_BEFORE_ROUND_7 = replace(DEFAULT_RULES, exchange_pins=False)
# D-70: the rules as they were before it (no paying captures).
_BEFORE_D70 = replace(DEFAULT_RULES, paying_captures=False)
# D-69: the rules as they were before it. Every `overlay-review` entry is a position the owner
# called wrong under these, so each must grade differently with them (the entries prove the rules).
_BEFORE_D69 = replace(
    _BEFORE_D70,
    delay_exempt_needs_cost=False,
    same_pieces_outrank=False,
    capture_plain_bar=False,
    parry_forced=False,
)
_REKEYED_BY_D70 = frozenset({"overlay-2-parry-then-loose-pawn"})
_D69_SWITCH = {
    "overlay-2-parry-then-loose-pawn": "parry_forced",
    "overlay-5-tempo-before-capture": "delay_exempt_needs_cost",
    "overlay-6-loose-pawn-capture": "capture_plain_bar",
    "overlay-8-push-before-fork": "delay_exempt_needs_cost",
}


def _key(entry: dict[str, Any], rules: GraderRules) -> tuple[str, list[str]]:
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        rules,
        _recorded_material(entry),
        _scores(entry),
        entry.get("scores_es_before"),
        _defences(entry),
    )
    return verdict.verdict, sorted(verdict.moves)


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "overlay-review" in e["tags"]], ids=lambda e: e["id"]
)
def test_overlay_review_entry_needs_d69(entry: dict[str, Any]) -> None:
    # Judged without D-70, which came after: it puts every paying capture in the key by itself
    # (review 6 no longer needs its D-69 rule) and gave review 2 a key of captures.
    by_d69 = _key(entry, _BEFORE_D70)
    if entry["id"] not in _REKEYED_BY_D70:
        assert by_d69 == (entry["expected"]["verdict"], entry["expected"]["moves"])
    assert _key(entry, _BEFORE_D69) != by_d69
    switch = _D69_SWITCH.get(entry["id"])
    if switch is not None:
        # The one rule that carries the entry.
        assert _key(entry, replace(_BEFORE_D70, **{switch: False})) != by_d69


def _key_and_smaller(entry: dict[str, Any], rules: GraderRules) -> tuple[str, list[str], list[str]]:
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        rules,
        _recorded_material(entry),
        _scores(entry),
        entry.get("scores_es_before"),
        _defences(entry),
    )
    return verdict.verdict, sorted(verdict.moves), sorted(verdict.smaller)


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "paying-capture" in e["tags"]], ids=lambda e: e["id"]
)
def test_paying_capture_entry_needs_d70(entry: dict[str, Any]) -> None:
    # Overlay review 9 to 11 and the older entries the rule re-keys: each grades differently
    # without it, in the key or in the smaller threats.
    expected = entry["expected"]
    graded = (expected["verdict"], expected["moves"], expected.get("smaller", []))
    assert _key_and_smaller(entry, DEFAULT_RULES) == graded
    assert _key_and_smaller(entry, _BEFORE_D70) != graded


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "capture-unguards" in e["tags"]], ids=lambda e: e["id"]
)
def test_capture_unguards_entry_needs_its_rule(entry: dict[str, Any]) -> None:
    # Overlay review 12: the capture pays on its own square and drops what it guarded. Only the
    # "minus what it leaves en prise" rule keeps it out of the key.
    expected = entry["expected"]
    graded = (expected["verdict"], expected["moves"], expected.get("smaller", []))
    assert _key_and_smaller(entry, DEFAULT_RULES) == graded
    plain = replace(DEFAULT_RULES, capture_minus_unguarded=False)
    assert _key_and_smaller(entry, plain) != graded


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "capture-unconfirmed" in e["tags"]], ids=lambda e: e["id"]
)
def test_unconfirmed_capture_entry_needs_its_rule(entry: dict[str, Any]) -> None:
    # A capture the search does not call a forced win, next to a smaller forced win: only the
    # "sets no tier for the forced wins" rule keeps the forced win in the key.
    expected = entry["expected"]
    graded = (expected["verdict"], expected["moves"], expected.get("smaller", []))
    assert _key_and_smaller(entry, DEFAULT_RULES) == graded
    plain = replace(DEFAULT_RULES, capture_tier_needs_search=False)
    assert _key_and_smaller(entry, plain) != graded


# D-73 (overlay review round 4): each entry with the switch its key depends on, and the key the
# rules gave without it.
_ROUND_4_RULES: tuple[tuple[str, str, tuple[str, list[str]]], ...] = (
    ("overlay-16-parry-a-move-later", "parry_a_move_later", ("threat", ["f4c7"])),
    ("overlay-19-pawn-trade-first", "trade_reads_line", ("threat", ["e5b2", "f6f2", "g6h5"])),
    ("anchor-2230789-37-lead2", "trade_reads_line", ("threat", ["b3b7", "e4f5"])),
    ("anchor-2230789-37-lead2", "delay_of_a_delay", ("threat", ["b3b7", "d5d6"])),
    ("seed-1281", "parry_any_capture", ("threat", ["f4b8"])),
    ("seed-1281", "parry_a_move_later", ("threat", ["d2e4"])),
)


@pytest.mark.parametrize(
    ("entry_id", "switch", "without"),
    _ROUND_4_RULES,
    ids=[f"{i}-{s}" for i, s, _ in _ROUND_4_RULES],
)
def test_round_4_entry_needs_its_rule(
    entry_id: str, switch: str, without: tuple[str, list[str]]
) -> None:
    entry = next(e for e in _ENTRIES if e["id"] == entry_id)
    assert _key(entry, DEFAULT_RULES) == (entry["expected"]["verdict"], entry["expected"]["moves"])
    assert _key(entry, replace(DEFAULT_RULES, **{switch: False})) == without


def test_a_capture_with_no_legal_recapture_is_no_trade() -> None:
    # Round 4 sheet (owner: keep Qxe4+). The static count priced Qxe4+ at nothing, since the
    # knight on c3 "guards" e4, but that knight is pinned to the king. No legal recapture, so the
    # trade clause does not read Bxc3+ off its line and Qxe4+ stays in the key.
    # Rule round 7: the count leaves the pinned knight out itself, so Qxe4+ pays a pawn and is
    # no trade by the count already. The legal-recapture test stays as the net below it (a
    # recapture that is illegal for another reason), and it is what keeps the move without the
    # round 7 rule.
    entry = next(e for e in _ENTRIES if e["id"] == "anchor-971216-16")
    null_board = null_move_board(chess.Board(entry["fen"]))
    queen_takes = chess.Move.from_uci("c6e4")
    assert capture_move_gain(null_board, queen_takes) == 1
    assert capture_move_gain(null_board, queen_takes, pins=False) == 0
    null_board.push(queen_takes)
    assert not any(m.to_square == chess.E4 for m in null_board.generate_legal_captures())
    assert "c6e4" in _key(entry, DEFAULT_RULES)[1]
    assert "c6e4" in _key(entry, _BEFORE_ROUND_7)[1]


def test_a_paying_capture_is_no_parry_by_the_wider_reading() -> None:
    # Round 4 sheet (owner: keep Qxd3). Qxd3 takes a knight and guards the knight on d1 the player
    # could take: the player's second capture is worth less, their best one (Bxf8) is not. A
    # capture that pays on its own square stays with the best-capture reading (D-65), so the
    # wider one (D-73) does not make it quiet.
    entry = next(e for e in _ENTRIES if e["id"] == "anchor-120490-50-lead1")
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
    )
    queen_takes = next(line for line in verdict.lines if line.move == "d8d3")
    assert (queen_takes.kind, queen_takes.parry, queen_takes.pays) == ("threat", False, 1)
    # The key is the same with the wider reading off: the rule never applied to this capture.
    assert _key(entry, replace(DEFAULT_RULES, parry_any_capture=False))[1] == sorted(verdict.moves)


def test_a_tempo_move_that_costs_more_than_the_parry_is_no_parry() -> None:
    # Overlay review 16 with Bc7 made dearer than the retreat Nc3: what it costs is then more than
    # the rescue, so the line is a threat although it plays the parry on the next move.
    entry = next(e for e in _ENTRIES if e["id"] == "overlay-16-parry-a-move-later")
    lines = _lines(entry)
    retreat = next(line for line in lines if line.pv[0] == "b5c3")
    assert retreat.cp is not None
    dearer = [
        replace(line, cp=retreat.cp + 100) if line.pv[0] == "f4c7" else line for line in lines
    ]
    verdict = classify_threat(
        chess.Board(entry["fen"]), entry["es_before"], dearer, material=_recorded_material(entry)
    )
    assert verdict.moves == ("f4c7",)


def test_a_check_before_the_capture_needs_both_delay_rules() -> None:
    # Overlay review 4: Nd3+ is exempt as a stand-out in some runs and half of a mutual pair in
    # all of them, so the key is Bxd2+ alone only with both D-69 delay rules.
    entry = next(e for e in _ENTRIES if e["id"] == "overlay-4-check-before-capture")
    assert _key(entry, DEFAULT_RULES) == ("threat", ["c3d2"])
    assert _key(entry, replace(DEFAULT_RULES, same_pieces_outrank=False))[1] == ["b2d3", "c3d2"]


_CHEAP = [e for e in _ENTRIES if e["material"]["nodes"] <= _RERUN_MAX_NODES]


@pytest.mark.parametrize("entry", _CHEAP, ids=[e["id"] for e in _CHEAP])
def test_material_search_reproduces_the_recording(entry: dict[str, Any]) -> None:
    assert forced_wins(null_move_board(chess.Board(entry["fen"]))) == _recorded_material(entry)


def test_fixture_coverage() -> None:
    assert len(_ENTRIES) >= _MIN_ENTRIES
    assert len(_CHEAP) >= _MIN_ENTRIES // 2
    tags = {tag for entry in _ENTRIES for tag in entry["tags"]}
    missing = [tag for tag in _REQUIRED_TAGS if tag not in tags]
    assert not missing


# --- The material test. a3 attacks the undefended bishop on b4; Black (the player) passes. ---

_FEN = "rnbq1rk1/pppp1ppp/4pn2/8/1bPP4/P1N5/1PQ1PPPP/R1B1KBNR b KQ - 0 5"
_QGD_FEN = "rnbqkbnr/ppp2ppp/4p3/3p4/2PP4/8/PP2PPPP/RNBQKBNR b KQkq - 0 3"
_BACK_RANK_FEN = "4r1k1/pp3ppp/2q5/8/3Q4/1BN5/PP3PPP/6K1 w - - 0 1"


def _wins(fen: str) -> dict[str, ForcedWin]:
    result = forced_wins(null_move_board(chess.Board(fen)))
    assert result.complete
    return {win.move: win for win in result.wins}


def test_material_test_finds_the_attacked_piece() -> None:
    wins = _wins(_FEN)
    assert set(wins) == {"a3b4"}
    win = wins["a3b4"]
    assert win.material >= 2  # the bishop, less what it can take with it
    assert win.mate_ply is None
    assert win.pv[0] == "a3b4"


def test_material_test_ignores_a_recaptured_pawn() -> None:
    # Queen's Gambit Declined: cxd5 exd5 wins nothing.
    assert _wins(_QGD_FEN) == {}


def test_material_test_finds_a_mate() -> None:
    win = _wins(_BACK_RANK_FEN)["e8e1"]
    assert win.mate_ply == 0
    assert win.material == 0
    assert win.pv == ("e8e1",)


def test_material_test_respects_the_minimum() -> None:
    null_board = null_move_board(chess.Board(_FEN))
    assert forced_wins(null_board, min_material=9).wins == ()


def test_material_test_stops_at_the_node_cap() -> None:
    result = forced_wins(null_move_board(chess.Board(_FEN)), node_cap=50)
    assert not result.complete
    assert result.nodes > 50


# D-67 spot-check R5.5, after the pass: three captures win a pawn at once, Nxf2 wins a second one
# a ply later, and seven quiet moves win the f2 pawn a move later.
_PAWN_GRAB_NULL_FEN = "6k1/p7/8/8/6PN/3n3P/1Pr2P2/1R4K1 b - - 2 36"


def test_material_wins_are_profiled_when_there_are_several() -> None:
    result = forced_wins(chess.Board(_PAWN_GRAB_NULL_FEN))
    wins = {win.move: win for win in result.wins}
    # Nxf2: a pawn at once, the h3 pawn two plies on.
    assert wins["d3f2"].gains == (1, 2, 2, 2)
    assert wins["d3f2"].captures == (("f2", 0), ("h3", 2))
    assert wins["c2f2"].gains == (1, 1, 1, 1)
    assert wins["c2f2"].captures == (("f2", 0),)
    # A waiting move wins a pawn a move later. Which pawn is the search's first line of several
    # equal ones: Nxb2, by the move order of rule round 5 (G1).
    assert wins["a7a6"].gains == (0, 1, 1, 1)
    assert wins["a7a6"].captures == (("b2", 2),)
    assert all(win.gains[-1] == win.material for win in result.wins)


def test_a_single_material_win_is_not_profiled() -> None:
    win = _wins(_FEN)["a3b4"]
    assert (win.gains, win.captures) == ((), ())


def test_a_capture_is_followed_to_where_the_piece_went() -> None:
    # The knight leaves b8 and is taken on c6: still the piece from b8, at line ply 4.
    board = chess.Board("1n2k3/8/8/8/8/8/8/R5K1 w - - 0 1")
    line = ("a1b1", "b8c6", "b1b6", "e8d7", "b6c6", "d7c6")
    assert line_captures(board, line) == (("b8", 4),)


def test_a_win_survives_the_json_round_trip() -> None:
    for win in forced_wins(chess.Board(_PAWN_GRAB_NULL_FEN)).wins:
        assert win_from_json(json.loads(json.dumps(win_json(win)))) == win


def test_material_test_leaves_the_board_untouched() -> None:
    null_board = null_move_board(chess.Board(_FEN))
    fen = null_board.fen()
    forced_wins(null_board)
    assert null_board.fen() == fen
    assert not null_board.move_stack


# --- The engine test, on synthetic lines (no forced material passed in). Black is the player. ---

_PUSH = ("g1f3", "d7d6")
_OTHERS = (("e2e3", "d7d6"), ("e2e4", "d7d6"), ("c1g5", "d7d6"))
_CP_TOP = 300  # White-POV eval at the end of the costly line
_CP_REST = 0


def _black_es(cp: int) -> float:
    es = player_es(cp, None, chess.BLACK)
    assert es is not None
    return es


# How much more the top line costs than each of the others.
_SPREAD = _black_es(_CP_REST) - _black_es(_CP_TOP)


def _four_lines() -> list[EngineLine]:
    rest = [EngineLine(pv, _CP_REST, None) for pv in _OTHERS]
    return [EngineLine(_PUSH, _CP_TOP, None), *rest]


def _engine_verdict(gain: float, lines: list[EngineLine], **rules: Any) -> str:
    """Grade with the top line costing `gain` and no forced material."""
    es_before = _black_es(_CP_TOP) + gain
    return classify_threat(
        chess.Board(_FEN), es_before, lines, replace(_MADE_UP_WINS, **rules), _NO_WINS
    ).verdict


def test_engine_test_at_the_es_threshold() -> None:
    assert _SPREAD > THREAT_STANDOUT_ES_MARGIN
    assert _engine_verdict(THREAT_ES_DROP + _EPS, _four_lines()) == "threat"
    assert _engine_verdict(THREAT_ES_DROP - _EPS, _four_lines()) == "none"


def test_engine_test_at_the_standout_margin() -> None:
    # The top line costs 0.40, the fourth-best 0.40 - _SPREAD: it stands out by exactly _SPREAD.
    gain = _SPREAD + THREAT_ES_DROP
    assert _engine_verdict(gain, _four_lines(), standout_es_margin=_SPREAD - _EPS) == "threat"
    assert _engine_verdict(gain, _four_lines(), standout_es_margin=_SPREAD + _EPS) == "unclear"


def test_costly_lines_that_do_not_stand_out_are_unclear() -> None:
    # The UAT puzzle: every opponent move costs the same, because the player needed their own.
    lines = [EngineLine(pv, _CP_TOP, None) for pv in (_PUSH, *_OTHERS)]
    es_before = _black_es(_CP_TOP) + 0.4
    verdict = classify_threat(chess.Board(_FEN), es_before, lines, _MADE_UP_WINS, _NO_WINS)
    assert verdict.verdict == "unclear"
    assert set(verdict.moves) == {pv[0] for pv in (_PUSH, *_OTHERS)}


def test_a_line_better_than_passing_does_not_lower_the_baseline() -> None:
    # The fourth-best line is good for the player (a negative cost): it counts as zero.
    gain = THREAT_ES_DROP + _EPS
    assert _SPREAD > gain
    assert _engine_verdict(gain, _four_lines()) == "threat"


# After Black passes, White has three legal moves: Ka2, h3, h4 (the rook holds the b-file).
_THREE_MOVES_FEN = "1r5k/8/8/8/8/8/7P/K7 b - - 0 1"
_THREE_MOVES = (("a1a2",), ("h2h3",), ("h2h4",))


def test_fewer_legal_moves_than_multipv_have_no_baseline() -> None:
    board = chess.Board(_THREE_MOVES_FEN)
    assert null_move_board(board).legal_moves.count() == len(_THREE_MOVES)
    lines = [EngineLine(pv, _CP_TOP, None) for pv in _THREE_MOVES]
    es_before = _black_es(_CP_TOP) + THREAT_ES_DROP + _EPS
    verdict = classify_threat(board, es_before, lines, _MADE_UP_WINS, _NO_WINS)
    assert verdict.verdict == "threat"


def test_a_lost_line_is_measured_against_the_last_line_left() -> None:
    # Overlay review 14: the search returned a root move twice, three distinct lines were left in
    # a position with many legal moves, and with a baseline of zero each of them was a threat.
    assert null_move_board(chess.Board(_FEN)).legal_moves.count() >= THREAT_SEARCH_MULTIPV
    equal = [EngineLine(pv, _CP_TOP, None) for pv in (_PUSH, *_OTHERS)]
    doubled = [equal[0], equal[0], *equal[1:3]]
    assert _engine_verdict(0.4, doubled) == "unclear"
    assert _engine_verdict(0.4, equal[: THREAT_SEARCH_MULTIPV - 1]) == "unclear"
    # A line that does stand out from the last one left is still a threat.
    assert _engine_verdict(_SPREAD + THREAT_ES_DROP, _four_lines()[:-1]) == "threat"


def test_engine_test_can_be_turned_off() -> None:
    assert _engine_verdict(0.4, _four_lines(), standout_es_margin=None) == "unclear"


# --- Both tests together ---


def _forced(move: str, material: int = 1) -> MaterialSearch:
    win = ForcedWin(move=move, material=material, mate_ply=None, pv=(move, "d7d6"))
    return MaterialSearch(wins=(win,), complete=True, nodes=1)


def test_forced_win_is_a_threat_at_no_es_cost() -> None:
    es_before = _black_es(_CP_REST)
    verdict = classify_threat(
        chess.Board(_FEN), es_before, _four_lines()[1:], _MADE_UP_WINS, _forced("e2e3")
    )
    assert verdict.verdict == "threat"
    assert verdict.moves == ("e2e3",)
    line = verdict.lines[0]
    assert (line.forced, line.material, line.kind) == (True, 1, "threat")


def test_forced_win_outside_the_engine_lines_is_a_line_of_its_own() -> None:
    es_before = _black_es(_CP_REST)
    verdict = classify_threat(
        chess.Board(_FEN), es_before, _four_lines()[1:], _MADE_UP_WINS, _forced("a3b4", 3)
    )
    assert verdict.verdict == "threat"
    assert verdict.moves == ("a3b4",)
    own = verdict.lines[-1]
    assert (own.move, own.gain, own.es_after, own.material) == ("a3b4", None, None, 3)
    assert own.pv == ("a3b4", "d7d6")


def test_forced_and_standout_moves_are_both_accepted() -> None:
    es_before = _black_es(_CP_TOP) + 0.4
    verdict = classify_threat(
        chess.Board(_FEN), es_before, _four_lines(), _MADE_UP_WINS, _forced("e2e3")
    )
    assert set(verdict.moves) == {"g1f3", "e2e3"}


# --- The material tier (D-62). UAT: with the queen en prise, e4, g4, c4 and dxc5 each "won
# material" and were accepted next to Nxd7, though they only rode on the queen capture. ---


def _wins_of(*wins: tuple[str, int, int | None]) -> MaterialSearch:
    found = tuple(
        ForcedWin(move, material, mate_ply, (move, "d7d6")) for move, material, mate_ply in wins
    )
    return MaterialSearch(wins=found, complete=True, nodes=1)


def _tier_verdict(material: MaterialSearch, **rules: Any) -> ThreatVerdict:
    # The top engine line (g1f3) stands out by the engine test; the others are quiet.
    es_before = _black_es(_CP_TOP) + 0.4
    return classify_threat(
        chess.Board(_FEN), es_before, _four_lines(), replace(_MADE_UP_WINS, **rules), material
    )


def test_a_forced_win_far_below_the_heaviest_is_not_a_threat() -> None:
    # a3b4 wins 6; g1f3 (costly, stands out) and e2e3 (cheap) win 2 on its back; h2h3 is outside
    # the engine's lines.
    material = _wins_of(("a3b4", 6, None), ("g1f3", 2, None), ("e2e3", 2, None), ("h2h3", 1, None))
    verdict = _tier_verdict(material)
    assert verdict.verdict == "threat"
    assert verdict.moves == ("a3b4",)
    kinds = {line.move: (line.kind, line.forced, line.material) for line in verdict.lines}
    # A rider is no threat by the engine test either, however much it stands out.
    assert kinds["g1f3"] == ("near", True, 2)
    assert kinds["e2e3"] == ("quiet", True, 2)
    assert kinds["h2h3"] == ("quiet", True, 1)
    assert kinds["a3b4"] == ("threat", True, 6)


def test_material_tier_boundary() -> None:
    inside = _wins_of(("a3b4", 3, None), ("e2e3", 3 - THREAT_MATERIAL_TIER_MARGIN, None))
    assert set(_tier_verdict(inside, standout_es_margin=None).moves) == {"a3b4", "e2e3"}
    below = _wins_of(("a3b4", 3, None), ("e2e3", 3 - THREAT_MATERIAL_TIER_MARGIN - 1, None))
    assert _tier_verdict(below, standout_es_margin=None).moves == ("a3b4",)


def test_a_mate_is_above_every_material_tier() -> None:
    # G3 (Phase 282 D-10): next to a forced mate no material win is a key move, however heavy.
    heavy = _wins_of(("a3b4", 9, None), ("e2e3", 0, 2), ("e2e4", 1, None))
    verdict = _tier_verdict(heavy, standout_es_margin=None)
    assert verdict.moves == ("e2e3",)
    kinds = {line.move: (line.kind, line.forced, line.delay) for line in verdict.lines}
    # The material wins ride on the mate: forced, out of the key, and no delays.
    assert kinds["a3b4"] == ("quiet", True, False)
    assert kinds["e2e4"] == ("quiet", True, False)


def test_without_the_mate_tier_a_mate_sets_no_tier() -> None:
    # The rules before round 5: a mate stays next to a heavy material win, and a pawn win stays
    # next to a mate.
    old = {"standout_es_margin": None, "mate_sets_tier": False}
    heavy = _wins_of(("a3b4", 9, None), ("e2e3", 0, 2), ("e2e4", 1, None))
    assert set(_tier_verdict(heavy, **old).moves) == {"a3b4", "e2e3"}
    light = _wins_of(("e2e3", 0, 2), ("e2e4", 1, None))
    assert set(_tier_verdict(light, **old).moves) == {"e2e3", "e2e4"}


def test_a_slower_mate_is_a_delay_of_the_fastest() -> None:
    # Two mates in one move each are both the key; a mate two moves later is a delay.
    mates = _wins_of(("e2e3", 0, 0), ("e2e4", 0, 0), ("h2h3", 0, 4))
    verdict = _tier_verdict(mates, standout_es_margin=None)
    assert set(verdict.moves) == {"e2e3", "e2e4"}
    slow = next(line for line in verdict.lines if line.move == "h2h3")
    assert (slow.kind, slow.delay, slow.mate_ply) == ("quiet", True, 4)
    # The only mate of the position is the key at any distance.
    assert _tier_verdict(_wins_of(("h2h3", 0, 4), ("a3b4", 3, None))).moves == ("h2h3",)


def test_no_engine_line_is_a_threat_next_to_a_forced_mate() -> None:
    # g1f3 stands out by the engine test, and without a mate it is the key.
    assert _tier_verdict(_NO_WINS).moves == ("g1f3",)
    verdict = _tier_verdict(_wins_of(("h2h3", 0, 0)))
    assert verdict.moves == ("h2h3",)
    assert next(line.kind for line in verdict.lines if line.move == "g1f3") == "near"


def test_a_paying_capture_next_to_a_mate_is_a_smaller_threat() -> None:
    # The board's own paying capture (axb4, a bishop) with the paying-capture rule on.
    verdict = classify_threat(
        chess.Board(_FEN), 0.5, [], material=_wins_of(("h2h3", 0, 0), ("a3b4", 3, None))
    )
    assert (verdict.moves, verdict.smaller) == (("h2h3",), ("a3b4",))
    plain = replace(DEFAULT_RULES, mate_sets_tier=False)
    old = classify_threat(
        chess.Board(_FEN), 0.5, [], plain, _wins_of(("h2h3", 0, 0), ("a3b4", 3, None))
    )
    assert (set(old.moves), old.smaller) == ({"h2h3", "a3b4"}, ())


def test_material_tier_can_be_turned_off() -> None:
    material = _wins_of(("a3b4", 6, None), ("e2e3", 1, None))
    verdict = _tier_verdict(material, standout_es_margin=None, material_tier_margin=None)
    assert set(verdict.moves) == {"a3b4", "e2e3"}


# --- The engine test next to a forced win (D-63). UAT: with a knight en prise, the quiet Bd6
# stood out (0.27 against 0.09) and was "also a threat" beside Qxg5, which cost 0.50. ---


def _beside_forced_win(cp_forced: int) -> ThreatVerdict:
    """g1f3 stands out by the engine test; e2e3 is a forced win whose line ends at `cp_forced`."""
    rest = [EngineLine(pv, _CP_REST, None) for pv in _OTHERS[1:]]
    lines = [EngineLine(_PUSH, _CP_TOP, None), EngineLine(_OTHERS[0], cp_forced, None), *rest]
    es_before = _black_es(_CP_TOP) + 0.4
    return classify_threat(chess.Board(_FEN), es_before, lines, _MADE_UP_WINS, _forced("e2e3", 3))


def test_a_standout_line_cheaper_than_the_forced_win_is_not_a_threat() -> None:
    verdict = _beside_forced_win(_CP_TOP + 1)
    assert verdict.moves == ("e2e3",)
    kinds = {line.move: line.kind for line in verdict.lines}
    assert kinds["g1f3"] == "near"


def test_a_standout_line_as_costly_as_the_forced_win_is_a_threat() -> None:
    assert set(_beside_forced_win(_CP_TOP).moves) == {"g1f3", "e2e3"}


def test_a_forced_win_outside_the_engine_lines_sets_no_bar() -> None:
    es_before = _black_es(_CP_TOP) + 0.4
    verdict = classify_threat(
        chess.Board(_FEN), es_before, _four_lines(), _MADE_UP_WINS, _forced("a3b4", 3)
    )
    assert set(verdict.moves) == {"g1f3", "a3b4"}


# --- The delay test (D-67). The owner's spot-check: with a rook pinned and en prise the key held 25
# moves, since every waiting move "forces" the rook a move later. Profiles are synthetic here:
# gains by depth (0 to 3 plies after the move) and the pieces taken, by square and line ply. ---


def _profiled(move: str, gains: tuple[int, ...], *captures: tuple[str, int]) -> ForcedWin:
    return ForcedWin(move, gains[-1], None, (move, "d7d6"), gains, captures)


def _delay_verdict(
    *wins: ForcedWin, lines: list[EngineLine] | None = None, **rules: Any
) -> ThreatVerdict:
    """Grade the given wins; by default no engine line is costly (nothing stands out)."""
    es_before = _black_es(_CP_REST) if lines is None else _black_es(_CP_TOP) + 0.4
    material = MaterialSearch(wins=wins, complete=True, nodes=1)
    return classify_threat(
        chess.Board(_FEN), es_before, lines or [], replace(_MADE_UP_WINS, **rules), material
    )


_TAKES_NOW = _profiled("a3b4", (2, 2, 2, 2), ("b4", 0))


def test_a_waiting_move_is_a_delay() -> None:
    # h2h3 does nothing; the bishop falls a move later.
    waiting = _profiled("h2h3", (0, 2, 2, 2), ("b4", 2))
    verdict = _delay_verdict(_TAKES_NOW, waiting)
    assert verdict.verdict == "threat"
    assert verdict.moves == ("a3b4",)
    lines = {line.move: line for line in verdict.lines}
    assert (lines["h2h3"].kind, lines["h2h3"].forced, lines["h2h3"].delay) == ("quiet", True, True)
    assert (lines["a3b4"].kind, lines["a3b4"].delay) == ("threat", False)


def test_a_slower_win_of_another_piece_is_a_delay() -> None:
    # As much, sooner: the slower move wins a different pawn, three plies later.
    slower = _profiled("e2e4", (0, 0, 0, 2), ("f7", 4), ("d7", 6))
    assert _delay_verdict(_TAKES_NOW, slower).moves == ("a3b4",)


def test_a_capture_that_wins_part_at_once_is_no_delay() -> None:
    # The draft rule's flaw: clocked by its full win, a capture that takes 2 at once and 1 more
    # later looked slower than a quiet move that wins 3 in one go, and left the key.
    capture = _profiled("a3b4", (2, 2, 3, 3), ("b4", 0), ("e6", 4))
    quiet = _profiled("c3b5", (0, 3, 3, 3), ("c7", 2))
    assert set(_delay_verdict(capture, quiet).moves) == {"a3b4", "c3b5"}


def test_a_bigger_win_is_no_delay_of_a_smaller_one() -> None:
    # Spot-check R5.10: Kxf2 takes a knight (3); Ng5 threatens mate and wins that knight and a
    # pawn (4), later. The capture never reaches 4, so the slower move stays.
    bigger = _profiled("g1f3", (0, 3, 3, 4), ("b4", 2), ("h7", 4))
    takes_now = _profiled("a3b4", (3, 3, 3, 3), ("b4", 0))
    assert set(_delay_verdict(takes_now, bigger).moves) == {"a3b4", "g1f3"}


def test_a_check_before_the_same_capture_is_a_delay() -> None:
    # Spot-check R5.13 (Bb4+ before Bxf1): the gains are equal at every depth, since the search
    # plays the check out; the capture comes two plies later. The second test catches it.
    check_first = _profiled("c2a4", (2, 2, 2, 2), ("b4", 2))
    verdict = _delay_verdict(_TAKES_NOW, check_first)
    assert verdict.moves == ("a3b4",)


def test_the_same_capture_by_another_piece_is_no_delay() -> None:
    # Two ways to take the same pawn at once (Rxb2 and Nxb2), and a capture of another pawn.
    other_piece = _profiled("c3b5", (2, 2, 2, 2), ("b4", 0))
    other_pawn = _profiled("c4c5", (2, 2, 2, 2), ("d6", 0))
    verdict = _delay_verdict(_TAKES_NOW, other_piece, other_pawn)
    assert set(verdict.moves) == {"a3b4", "c3b5", "c4c5"}


def test_a_trade_before_the_capture_is_no_delay() -> None:
    # Spot-check R5.11 (Bxc3+ then Qxb5): the trade takes a piece the direct capture does not.
    trade_first = _profiled("c3d5", (2, 2, 2, 2), ("d5", 0), ("b4", 2))
    assert set(_delay_verdict(_TAKES_NOW, trade_first).moves) == {"a3b4", "c3d5"}


def test_a_delay_that_stands_out_stays_in_the_key() -> None:
    # Spot-check R5.13: Bd4 is the engine's own threat (it costs 0.42 and stands out), and the
    # material search reads it as Bxf1 a move later. g1f3 is the top engine line here.
    quiet = _profiled("g1f3", (0, 1, 1, 3), ("b4", 2), ("e6", 4))
    capture = _profiled("a3b4", (2, 2, 2, 3), ("b4", 0), ("e6", 4))
    assert set(_delay_verdict(capture, quiet, lines=_four_lines()).moves) == {"a3b4", "g1f3"}
    # Without the engine test nothing stands out, and the quiet move is a delay.
    off = _delay_verdict(capture, quiet, lines=_four_lines(), standout_es_margin=None)
    assert off.moves == ("a3b4",)
    kinds = {line.move: (line.kind, line.delay) for line in off.lines}
    # A costly delay is a near line, as a costly rider is.
    assert kinds["g1f3"] == ("near", True)


def test_a_mate_is_never_a_delay_of_a_material_win() -> None:
    mate = ForcedWin("e2e3", 0, 4, ("e2e3", "d7d6"))
    # G3: the mate is the key, the capture rides on it.
    assert _delay_verdict(_TAKES_NOW, mate).moves == ("e2e3",)
    # The rules before round 5: both, and the mate is no delay of the faster capture.
    assert set(_delay_verdict(_TAKES_NOW, mate, mate_sets_tier=False).moves) == {"a3b4", "e2e3"}


def test_an_unprofiled_win_is_kept() -> None:
    # The profile's node cap: a win without a profile is neither a delay nor a reason for one.
    unprofiled = ForcedWin("h2h3", 2, None, ("h2h3", "d7d6"))
    assert set(_delay_verdict(_TAKES_NOW, unprofiled).moves) == {"a3b4", "h2h3"}


def test_a_rider_is_not_compared() -> None:
    # A win below the tier (D-62) is out of the key already and cannot make a delay of another.
    heavy = _profiled("a3b4", (0, 0, 0, 6), ("b4", 4))
    rider = _profiled("h2h3", (1, 1, 1, 1), ("f7", 0))
    verdict = _delay_verdict(heavy, rider)
    assert verdict.moves == ("a3b4",)
    assert not {line.move: line.delay for line in verdict.lines}["h2h3"]


def test_a_check_in_front_of_the_capture_is_its_delay_though_it_scores_sooner() -> None:
    # Recorded position seed-534: gxf3 pays only after the exchange, Re5+ takes the same pawn a
    # move later. One wins as much sooner, the other takes the same piece sooner, so each made the
    # other redundant and both stayed. D-69 (overlay review 4, Nd3+ in front of Bxd2+): taking the
    # same pieces sooner outranks, the check leaves.
    capture = _profiled("a3b4", (0, 0, 1, 1), ("b4", 0))
    check_first = _profiled("c2a4", (1, 1, 1, 1), ("b4", 2))
    assert _delay_verdict(capture, check_first).moves == ("a3b4",)
    both = _delay_verdict(capture, check_first, same_pieces_outrank=False)
    assert set(both.moves) == {"a3b4", "c2a4"}


def test_a_move_only_a_delay_makes_redundant_leaves_too() -> None:
    # An unrelated capture wins as much sooner than the slow capture, which leaves the key. The
    # check in front of the slow capture is a delay of a delay and leaves with it (D-73, round 4
    # sheet: d6+ in front of exf5, itself a trade in front of Qxb7's pawn; the owner: drop d6+).
    capture = _profiled("a3b4", (0, 0, 1, 1), ("b4", 0))
    check_first = _profiled("c2a4", (1, 1, 1, 1), ("b4", 2))
    elsewhere = _profiled("c4c5", (1, 1, 1, 1), ("d6", 0))
    assert _delay_verdict(capture, check_first, elsewhere).moves == ("c4c5",)
    # The rule off: the check stays, since nothing left in the key makes it redundant.
    unchained = _delay_verdict(capture, check_first, elsewhere, delay_of_a_delay=False)
    assert set(unchained.moves) == {"c2a4", "c4c5"}


def test_two_wins_that_only_make_each_other_redundant_stay_with_the_chained_rule() -> None:
    # The chained rule needs a delay that left for a win that stays. A pair that only points at
    # each other is never settled, so both stay as before.
    capture = _profiled("a3b4", (0, 0, 1, 1), ("b4", 0))
    check_first = _profiled("c2a4", (1, 1, 1, 1), ("b4", 2))
    both = _delay_verdict(capture, check_first, same_pieces_outrank=False)
    assert set(both.moves) == {"a3b4", "c2a4"}


def test_a_delay_of_a_delay_leaves_the_key() -> None:
    # h2h3 is slower than e2e4, which is slower than the capture: both leave for the capture.
    slower = _profiled("e2e4", (0, 2, 2, 2), ("f7", 2))
    slowest = _profiled("h2h3", (0, 0, 0, 2), ("f7", 4))
    assert _delay_verdict(_TAKES_NOW, slower, slowest).moves == ("a3b4",)


def test_delay_test_can_be_turned_off() -> None:
    waiting = _profiled("h2h3", (0, 2, 2, 2), ("b4", 2))
    assert set(_delay_verdict(_TAKES_NOW, waiting, delay_test=False).moves) == {"a3b4", "h2h3"}


# --- The static exchange and the parry test (D-65). UAT: White had just played Nxe4 and Black
# could take back; the knight's safe retreats stood out by the engine test and were "threats". ---

_UAT_PARRY_FEN = "r4rk1/pp2ppbp/2n3p1/q2p1b2/3PNB2/4QN2/PPP2PPP/2KR1B1R b - - 0 12"
_UAT_PARRY_ES = 0.7477
_RETREATS = ("e4c3", "e4g3", "e4c5")
# White-POV evals: a retreat keeps the knight, the fourth line leaves it to be taken.
_CP_KEPT = 250
_CP_TAKEN = -300


def test_capture_gain_counts_attackers_and_defenders() -> None:
    # An undefended piece is worth its value, a pawn defended by a pawn nothing.
    assert capture_gain(chess.Board(_FEN), chess.B4, chess.WHITE) == 3
    assert capture_gain(chess.Board(_QGD_FEN), chess.D5, chess.WHITE) == 0
    # A defended rook is won only with a second rook behind the first (the line opens).
    assert (
        capture_gain(chess.Board("3rk3/8/8/3r4/8/8/3R4/4K3 w - - 0 1"), chess.D5, chess.WHITE) == 0
    )
    assert (
        capture_gain(chess.Board("3rk3/8/8/3r4/8/8/3R4/3RK3 w - - 0 1"), chess.D5, chess.WHITE) == 5
    )
    # The king takes last: not a defended piece.
    assert (
        capture_gain(chess.Board("4k3/8/8/8/8/2p5/3n4/4K3 w - - 0 1"), chess.D2, chess.WHITE) == 0
    )
    assert capture_gain(chess.Board("4k3/8/8/8/8/8/3n4/4K3 w - - 0 1"), chess.D2, chess.WHITE) == 3
    # No enemy piece on the square.
    assert capture_gain(chess.Board(_FEN), chess.C3, chess.WHITE) == 0
    assert capture_gain(chess.Board(_FEN), chess.E4, chess.WHITE) == 0


def test_capture_targets_are_the_profitable_captures() -> None:
    # The knight on e4 (bishop or pawn takes) and the a2 pawn (the queen takes).
    assert capture_targets(chess.Board(_UAT_PARRY_FEN)) == {chess.E4: 3, chess.A2: 1}
    # Queen's Gambit: dxc4 pays (nothing defends c4 yet); the start position has no capture.
    assert capture_targets(chess.Board(_QGD_FEN)) == {chess.C4: 1}
    assert capture_targets(chess.Board()) == {}


def _parry_verdict(
    fourth: str = "h2h3", material: MaterialSearch = _NO_WINS, **rules: Any
) -> ThreatVerdict:
    lines = [EngineLine((move, "a8c8"), _CP_KEPT, None) for move in _RETREATS]
    lines.append(EngineLine((fourth, "f5e4"), _CP_TAKEN, None))
    return classify_threat(
        chess.Board(_UAT_PARRY_FEN),
        _UAT_PARRY_ES,
        lines,
        replace(DEFAULT_RULES, **rules),
        material,
    )


def test_moving_the_attacked_piece_away_is_no_threat() -> None:
    verdict = _parry_verdict()
    assert verdict.verdict == "none"
    by_move = {line.move: line for line in verdict.lines}
    for move in _RETREATS:
        line = by_move[move]
        assert line.gain is not None and line.gain > THREAT_ES_DROP
        assert (line.kind, line.parry) == ("quiet", True)
    assert not by_move["h2h3"].parry


def test_without_the_parry_test_the_retreats_stand_out() -> None:
    # The rules before D-65: this is the verdict the UAT puzzle showed.
    verdict = _parry_verdict(parry_test=False)
    assert verdict.verdict == "threat"
    assert set(verdict.moves) == set(_RETREATS)


def test_defending_the_attacked_piece_is_a_parry() -> None:
    # Bd3 gives the knight a second defender: taking it still wins, but less.
    assert {line.move: line.parry for line in _parry_verdict("f1d3").lines}["f1d3"]


def test_taking_away_a_lesser_capture_is_a_parry() -> None:
    # a3 saves the a2 pawn; the knight, the player's best capture, stays en prise. D-73 (round 4
    # sheet, `seed-1281`): a parry takes away any capture the player had.
    assert {line.move: line.parry for line in _parry_verdict("a2a3").lines}["a2a3"]
    # The rule off: only a move that makes the best capture worth less is a parry (D-65 as built).
    best_only = _parry_verdict("a2a3", parry_any_capture=False)
    assert not {line.move: line.parry for line in best_only.lines}["a2a3"]


def test_a_forced_win_is_a_threat_though_it_moves_the_attacked_piece() -> None:
    # The material test counts from the board as it stands, so a retreat that wins on its own
    # (a fork) is a threat; the other retreats stay parries.
    # The fork's line takes the b7 pawn, which nothing could take before the move.
    fork = ForcedWin(move="e4c5", material=2, mate_ply=None, pv=("e4c5", "a8c8", "c5b7"))
    verdict = _parry_verdict(material=MaterialSearch(wins=(fork,), complete=True, nodes=1))
    assert verdict.moves == ("e4c5",)
    by_move = {line.move: line for line in verdict.lines}
    assert (by_move["e4c5"].kind, by_move["e4c5"].parry) == ("threat", False)
    assert (by_move["e4c3"].kind, by_move["e4c3"].parry) == ("quiet", True)


def test_a_check_that_leaves_the_piece_en_prise_is_no_parry() -> None:
    # White can take the knight on d5. Bb4+ leaves it there (the static count ignores the
    # check); Nf6 moves it away.
    board = chess.Board("4kb2/8/8/3n4/4P3/8/8/4K3 w - - 0 1")
    costly, cheap = -300, 200  # white-POV evals
    lines = [
        EngineLine(("f8b4",), costly, None),
        EngineLine(("d5f6",), costly, None),
        EngineLine(("e8d8",), cheap, None),
        EngineLine(("e8e7",), cheap, None),
    ]
    es_before = player_es(cheap, None, chess.WHITE)
    assert es_before is not None
    verdict = classify_threat(board, es_before, lines, material=_NO_WINS)
    assert verdict.moves == ("f8b4",)
    assert {line.move: line.parry for line in verdict.lines} == {
        "f8b4": False,
        "d5f6": True,
        "e8d8": False,
        "e8e7": False,
    }


def test_a_drawn_parry_is_quiet_by_its_own_line() -> None:
    # D-48's restricted search of an arrow outside the graded lines: a costly parry is not "near".
    line = grade_line(
        chess.Board(_UAT_PARRY_FEN), _UAT_PARRY_ES, EngineLine(("e4d2",), _CP_KEPT, None)
    )
    assert line is not None and line.gain is not None and line.gain > THREAT_ES_DROP
    assert (line.kind, line.parry) == ("quiet", True)


def test_a_drawn_parry_that_loses_to_a_strong_answer_is_refuted() -> None:
    # Owner's report: exf3 takes the bishop White attacked e4 with (a parry by D-65), but opens the
    # e-file for Rxe7. The solution must name Rxe7, not call the move a parry.
    board = chess.Board("r1b2rk1/1pp1q1b1/p2p2pp/3P4/1BPpp3/P4B2/1P3PPP/R2QR1K1 w - - 0 19")
    es_before = 0.486
    line = grade_line(board, es_before, EngineLine(("e4f3", "e1e7"), 435, None))
    assert line is not None
    assert (line.kind, line.parry, line.refuted) == ("quiet", True, True)
    # A move that costs the player something is not refuted.
    holds = grade_line(board, es_before, EngineLine(("e4e3", "f2e3"), -160, None))
    assert holds is not None and not holds.refuted


def test_material_test_runs_when_no_search_is_passed() -> None:
    verdict = classify_threat(chess.Board(_FEN), 0.5, [])
    assert verdict.verdict == "threat"
    assert verdict.moves == ("a3b4",)
    assert verdict.complete


def test_incomplete_material_search_is_reported() -> None:
    capped = MaterialSearch(wins=(), complete=False, nodes=1)
    assert not classify_threat(chess.Board(_FEN), 0.5, [], DEFAULT_RULES, capped).complete


def test_a_single_arrow_line_is_never_a_threat() -> None:
    board = chess.Board(_FEN)
    costly = grade_line(board, _black_es(_CP_TOP) + 0.4, EngineLine(_PUSH, _CP_TOP, None))
    cheap = grade_line(board, _black_es(_CP_TOP) + 0.1, EngineLine(_PUSH, _CP_TOP, None))
    assert costly is not None and costly.kind == "near"
    assert cheap is not None and cheap.kind == "quiet"


def test_engine_mate_line_carries_the_mate_ply() -> None:
    board = chess.Board(_FEN)
    line = grade_line(board, 0.5, EngineLine(_PUSH, None, 2))  # White mates in 2
    assert line is not None and line.mate_ply == 2
    own_mate = grade_line(board, 0.5, EngineLine(_PUSH, None, -2))  # the player mates
    assert own_mate is not None and own_mate.mate_ply is None


def test_repeated_first_move_keeps_the_first_line() -> None:
    stale = EngineLine((_PUSH[0], "b8c6"), -300, None)  # a stale second copy of the same root move
    verdict = classify_threat(
        chess.Board(_FEN), 0.5, [EngineLine(_PUSH, _CP_TOP, None), stale], _MADE_UP_WINS, _NO_WINS
    )
    assert [line.move for line in verdict.lines] == [_PUSH[0]]


def test_lines_without_move_or_score_are_ignored() -> None:
    verdict = classify_threat(
        chess.Board(_FEN),
        0.5,
        [EngineLine((), 100, None), EngineLine(_PUSH, None, None)],
        _MADE_UP_WINS,
        _NO_WINS,
    )
    assert verdict.verdict == "none"
    assert verdict.lines == ()


def test_in_check_is_refused_and_ineligible() -> None:
    board = chess.Board("4k3/8/8/8/8/8/4q3/4K3 w - - 0 1")
    assert not question_eligible(board, 0.5)
    with pytest.raises(ValueError):
        classify_threat(board, 0.5, [])


def test_eligibility_band() -> None:
    # D-56: an eval between -2 and +4.5 from the player (the upper bound was +3 until 2026-12-20).
    board = chess.Board(_FEN)
    assert question_eligible(board, 0.5)
    assert question_eligible(board, QUESTION_ES_LOW)
    assert question_eligible(board, QUESTION_ES_HIGH)
    assert not question_eligible(board, QUESTION_ES_LOW - _EPS)
    assert not question_eligible(board, QUESTION_ES_HIGH + _EPS)
    assert not question_eligible(board, None)
    assert 0.30 < QUESTION_ES_LOW < 0.35
    assert 0.80 < QUESTION_ES_HIGH < 0.86
    # A piece up is still asked, a decided game is not.
    assert question_eligible(board, eval_cp_to_expected_score(400, "white"))
    assert not question_eligible(board, eval_cp_to_expected_score(500, "white"))
    assert not question_eligible(board, eval_cp_to_expected_score(-250, "white"))


def test_null_move_board_leaves_the_input_untouched() -> None:
    board = chess.Board(_FEN)
    null_board = null_move_board(board)
    assert board.fen() == _FEN
    assert null_board.turn == chess.WHITE
    assert not null_board.move_stack


# ---------------------------------------------------------------------------
# Paying captures (D-70)
# ---------------------------------------------------------------------------

# Overlay review 10 after the pass: bishop or knight takes the pawn on e5, defended by the bishop
# on f4 alone.
_TWO_TAKERS_NULL_FEN = "rnb1k2r/ppp1ppbp/6p1/4P3/5Bn1/2N5/PPP2PPP/3RKBNR b Kkq - 2 8"
# Overlay review 9: the e5 pawn takes a bishop (f4) or a pawn (d4); the queen can take d4 too.
_PIECE_AND_PAWN_FEN = "rnbqk2r/ppp1ppbp/5np1/4p3/3P1B2/2N5/PPP2PPP/R2QKBNR w KQkq - 0 6"


def test_capture_move_gain_counts_the_exchange_with_that_piece_first() -> None:
    board = chess.Board(_TWO_TAKERS_NULL_FEN)
    # Either minor piece takes a pawn and is traded for the bishop that takes back.
    assert capture_move_gain(board, chess.Move.from_uci("g7e5")) == 1
    assert capture_move_gain(board, chess.Move.from_uci("g4e5")) == 1
    # Nxf2 takes a pawn the king defends: a knight for a pawn does not pay.
    assert capture_move_gain(board, chess.Move.from_uci("g4f2")) == 0
    # No capture at all.
    assert capture_move_gain(board, chess.Move.from_uci("e8g8")) == 0


def test_capture_move_gain_leaves_out_what_the_count_cannot_price() -> None:
    # A queen takes a pawn that a pawn defends: the cheapest attacker is not the question.
    defended = chess.Board("4k3/8/2p5/3p4/8/8/3Q4/4K3 w - - 0 1")
    assert capture_move_gain(defended, chess.Move.from_uci("d2d5")) == 0
    # En passant and a capture that promotes are left to the search.
    en_passant = chess.Board("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1")
    assert capture_move_gain(en_passant, chess.Move.from_uci("e5d6")) == 0
    promotes = chess.Board("1n2k3/P7/8/8/8/8/8/4K3 w - - 0 1")
    assert capture_move_gain(promotes, chess.Move.from_uci("a7b8q")) == 0
    # "Taking" the king of a side that passed while in check is no capture.
    in_check = chess.Board("4k3/8/8/8/8/8/4r3/4K3 b - - 0 1")
    assert capture_move_gain(in_check, chess.Move.from_uci("e2e1")) == 0


# --- Rule round 7: pins in the capture count. The owner's Disagree report on prod window 1217,
# question 2: "Isn't Bxe5 just a trade? The knight is pinned to the king and can't take the pawn
# on e5". White to move; after a pass Black's Bxe5 dxe5 leaves the knight on d7 pinned by the
# bishop on b5, so nothing takes the pawn on e5. ---
_PINNED_RETAKER_FEN = "r1bqk2r/1p1n2p1/p2bp2p/1B1pNp2/Q2P4/2N1P3/PP3PPP/R4RK1 w kq - 4 13"
# The pawn on d5 is guarded by a knight that the rook on e1 pins to the king.
_PINNED_GUARD_FEN = "4k3/4n3/8/3p4/8/1B6/8/4R1K1 w - - 0 1"


def test_a_pinned_piece_takes_no_part_in_the_capture_count() -> None:
    null_board = null_move_board(chess.Board(_PINNED_RETAKER_FEN))
    bxe5 = chess.Move.from_uci("d6e5")
    # Bishop for knight; the pinned knight does not win the pawn back.
    assert capture_move_gain(null_board, bxe5) == 0
    assert capture_move_gain(null_board, bxe5, pins=False) == 1
    # The other direction: a guard that is pinned guards nothing.
    guarded = chess.Board(_PINNED_GUARD_FEN)
    assert capture_move_gain(guarded, chess.Move.from_uci("b3d5")) == 1
    assert capture_move_gain(guarded, chess.Move.from_uci("b3d5"), pins=False) == 0
    # The parry test's count stays blind to pins unless asked (D-65).
    assert capture_gain(guarded, chess.D5, chess.WHITE) == 0
    assert capture_gain(guarded, chess.D5, chess.WHITE, pins=True) == 1


def test_a_pinned_piece_still_captures_along_the_pin_line() -> None:
    # The rook on e7 is pinned by the rook on e1 and may take it.
    board = chess.Board("4k3/4r3/8/8/8/8/7K/4R3 b - - 0 1")
    assert capture_gain(board, chess.E1, chess.BLACK, pins=True) == 5
    # A bishop pinned on the same file cannot take a knight beside the line.
    board = chess.Board("4k3/4b3/3N4/8/8/8/7K/4R3 b - - 0 1")
    assert capture_gain(board, chess.D6, chess.BLACK, pins=True) == 0
    assert capture_gain(board, chess.D6, chess.BLACK) == 3


def test_a_trade_that_only_a_pinned_piece_turns_into_a_win_is_no_threat() -> None:
    board = chess.Board(_PINNED_RETAKER_FEN)
    assert classify_threat(board, 0.58, [], material=_NO_WINS).verdict == "none"
    # The rules before round 7: Bxe5 was the key, a capture said to pay a pawn.
    before = classify_threat(board, 0.58, [], _BEFORE_ROUND_7, _NO_WINS)
    assert (before.verdict, before.moves) == ("threat", ("d6e5",))


def test_a_capture_of_a_piece_only_a_pinned_piece_guards_is_a_threat() -> None:
    # The question position: Black to move, and after a pass White takes on d5.
    question = chess.Board(_PINNED_GUARD_FEN)
    question.turn = chess.BLACK
    verdict = classify_threat(question, 0.5, [], material=_NO_WINS)
    assert (verdict.verdict, verdict.moves) == ("threat", ("b3d5",))
    assert classify_threat(question, 0.5, [], _BEFORE_ROUND_7, _NO_WINS).verdict == "none"


def test_a_paying_capture_is_a_threat_without_a_forced_win_or_an_engine_line() -> None:
    board = chess.Board(_TWO_TAKERS_NULL_FEN)
    board.push(chess.Move.null())  # the question position: White to move
    verdict = classify_threat(board, 0.5, [], material=_NO_WINS)
    assert verdict.verdict == "threat"
    assert set(verdict.moves) == {"g7e5", "g4e5"}
    assert verdict.smaller == ()
    line = next(line for line in verdict.lines if line.move == "g4e5")
    # A line of its own: the capture alone, no engine score, nothing forced.
    assert (line.pv, line.gain, line.es_after, line.forced, line.pays) == (
        ("g4e5",),
        None,
        None,
        False,
        1,
    )
    # Without the rule the position holds nothing.
    assert classify_threat(board, 0.5, [], _BEFORE_D70, _NO_WINS).verdict == "none"


def test_a_paying_capture_below_the_tier_is_a_smaller_threat() -> None:
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    verdict = classify_threat(board, 0.5, [], material=_NO_WINS)
    # exf4 takes a bishop (3), so the tier starts at 2: the two pawn captures are below it.
    assert verdict.moves == ("e5f4",)
    assert set(verdict.smaller) == {"e5d4", "d8d4"}
    smaller = {line.move: line for line in verdict.lines if line.smaller}
    assert {move: (line.kind, line.pays) for move, line in smaller.items()} == {
        "e5d4": ("quiet", 1),
        "d8d4": ("quiet", 1),
    }
    # Without a tier every paying capture is in the key (the calibration variant).
    untiered = classify_threat(
        board, 0.5, [], replace(DEFAULT_RULES, material_tier_margin=None), _NO_WINS
    )
    assert set(untiered.moves) == {"e5f4", "e5d4", "d8d4"}
    assert untiered.smaller == ()


def test_a_capture_the_search_confirms_sets_the_tier_for_the_forced_wins() -> None:
    # A forced pawn by a quiet move next to a capture that takes a bishop and that the search
    # calls a forced win too: the capture is the biggest threat, the forced pawn a rider (D-62),
    # not a smaller threat (it takes nothing).
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    wins = (
        ForcedWin(move="e5f4", material=3, mate_ply=None, pv=("e5f4", "d7d6")),
        ForcedWin(move="c8g4", material=1, mate_ply=None, pv=("c8g4", "d7d6")),
    )
    verdict = classify_threat(
        board, 0.5, [], material=MaterialSearch(wins=wins, complete=True, nodes=1)
    )
    assert verdict.moves == ("e5f4",)
    rider = next(line for line in verdict.lines if line.move == "c8g4")
    assert (rider.kind, rider.forced, rider.smaller) == ("quiet", True, False)


def test_a_capture_the_search_does_not_confirm_sets_no_tier_for_the_forced_wins() -> None:
    # The same position, and the search forces nothing with exf4 (a tactic may refute it): the
    # capture is in the key by what it takes, and the sound forced pawn stays in next to it.
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    verdict = classify_threat(board, 0.5, [], material=_forced("c8g4", 1))
    assert set(verdict.moves) == {"e5f4", "c8g4"}
    # Among the captures the bishop still sets the tier: the two pawn captures are smaller.
    assert set(verdict.smaller) == {"e5d4", "d8d4"}
    # The rule off: the unconfirmed capture pushes the forced pawn out of the key.
    plain = replace(DEFAULT_RULES, capture_tier_needs_search=False)
    assert classify_threat(board, 0.5, [], plain, _forced("c8g4", 1)).moves == ("e5f4",)


def test_the_bigger_of_the_two_counts_keeps_a_capture_in_the_key() -> None:
    # exd4 pays a pawn on its square; a search that forces a piece with it puts it in the tier.
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    verdict = classify_threat(board, 0.5, [], material=_forced("e5d4", 3))
    assert set(verdict.moves) == {"e5f4", "e5d4"}
    assert verdict.smaller == ("d8d4",)


def test_paying_captures_are_part_of_the_material_test() -> None:
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    # Material test off: no paying captures either.
    engine_only = classify_threat(board, 0.5, [], replace(DEFAULT_RULES, min_material=None))
    assert engine_only.verdict == "none"
    # From two points: the pawn captures are no threats of any size.
    from_two = classify_threat(board, 0.5, [], replace(DEFAULT_RULES, min_material=2), _NO_WINS)
    assert (from_two.moves, from_two.smaller) == (("e5f4",), ())


def test_capture_threats_splits_the_captures_alone() -> None:
    board = chess.Board(_PIECE_AND_PAWN_FEN)
    key, smaller = capture_threats(null_move_board(board))
    assert key == ("e5f4",)
    assert set(smaller) == {"e5d4", "d8d4"}


# Owner UAT (game 3257942, ply 63): the e5 pawn guards the bishop on d4, which the king attacks.
_GUARD_TAKES_FEN = "6k1/pR5p/5pp1/4p3/2Kb1P2/3P3P/P1R3P1/3r4 w - - 0 33"


def test_a_capture_that_unguards_a_bigger_piece_is_no_threat() -> None:
    board = chess.Board(_GUARD_TAKES_FEN)
    null_board = null_move_board(board)
    # exf4 takes a loose pawn: +1 on its square.
    assert capture_move_gain(null_board, chess.Move.from_uci("e5f4")) == 1
    # But the bishop it guarded falls to Kxd4: nothing is won, so nothing is drawn.
    verdict = classify_threat(board, 0.5, [], material=_NO_WINS)
    assert (verdict.verdict, verdict.moves, verdict.smaller) == ("none", (), ())
    # The rule off: the count on the capture's own square alone.
    plain = replace(DEFAULT_RULES, capture_minus_unguarded=False)
    assert classify_threat(board, 0.5, [], plain, _NO_WINS).moves == ("e5f4",)


def test_a_capture_answered_by_what_the_player_had_before_keeps_its_size() -> None:
    # Overlay review 11: Nxa8 was there before the pass, so it comes off no capture's size.
    board = chess.Board("rn3rk1/ppN1ppbp/6p1/4Pb2/5Bn1/8/PPP2PPP/3RKBNR w K - 1 10")
    verdict = classify_threat(board, 0.5, [], material=_NO_WINS)
    assert set(verdict.moves) == {"f5c2", "g7e5", "g4e5"}
    assert {line.move: line.pays for line in verdict.lines} == {"f5c2": 1, "g7e5": 1, "g4e5": 1}


# --- Overlay review round 3 (D-72): two rules, each a switch. Each is tested on the review's own
# position with the real material search and no engine lines. ---

# Review 15 (game 3252408, ply 25): Bxg1 Rxg1 dxe4 next to dxe4 and Nxe4.
_TRADE_FIRST_FEN = "rn1q1rk1/bp3ppp/p4n2/3p4/4P3/1N6/PPPPQ1PP/R1B1K1NR w KQ - 3 14"
# R5.11 of the second spot-check sheet: Bxc3+ bxc3 Qxb5 next to Qxb5. The knight on c3 guards
# the bishop on b5, and the owner kept Bxc3+ ("a valid capture-the-defender tactic").
_TRADED_DEFENDER_FEN = "r1b1k1nr/pp3ppp/1qn5/1B1pN3/1bpP4/2N1B3/PPP2PPP/R2QK2R w KQkq - 2 9"
# Review 13 (game 3257851, ply 28): Nxf6+ gxf6 Bb7 Rb8 Bxa6, then Rb6 traps the bishop.
_WON_BACK_FEN = "2rq1rk1/2pb1ppp/p2bpn2/1p2n3/1P2N3/P2P2PP/1B1NPPB1/2RQ1RK1 b - - 7 15"
# Review 8: Nc7+ forks king and rook; nothing comes back.
_FORK_FEN = "r2qk2r/1p1b1pp1/2n1pn1p/pNbp4/5B2/P2BPN2/1PP2PPP/R2Q1RK1 b kq - 3 10"
_ANY_ES = 0.5


def _candidate_key(fen: str, **rules: Any) -> set[str]:
    """The key as SAN, from the material search alone."""
    board = chess.Board(fen)
    verdict = classify_threat(board, _ANY_ES, [], replace(DEFAULT_RULES, **rules))
    null_board = null_move_board(board)
    return {null_board.san(chess.Move.from_uci(move)) for move in verdict.moves}


def test_a_trade_in_front_of_the_same_capture_is_a_delay() -> None:
    assert _candidate_key(_TRADE_FIRST_FEN) == {"dxe4", "Nxe4"}
    # The rule off: the trade is in the key next to the capture it delays.
    assert _candidate_key(_TRADE_FIRST_FEN, trade_first_delay=False) == {"dxe4", "Nxe4", "Bxg1"}


def test_a_trade_that_takes_the_defender_stays() -> None:
    key = _candidate_key(_TRADED_DEFENDER_FEN)
    assert {"Qxb5", "Bxc3+"} <= key
    assert _candidate_key(_TRADED_DEFENDER_FEN, trade_first_delay=False) == key


def test_a_win_the_defender_wins_back_is_none() -> None:
    assert _candidate_key(_WON_BACK_FEN) == set()
    # The rule off: the pawn the search wins on its last ply is a threat.
    assert _candidate_key(_WON_BACK_FEN, confirm_search_wins=False) == {"Nxf6+"}


def test_a_win_that_stays_won_is_confirmed() -> None:
    assert "Nc7+" in _candidate_key(_FORK_FEN)
    assert "Nc7+" in _candidate_key(_FORK_FEN, confirm_search_wins=False)


def test_a_won_back_win_the_engine_backs_stays() -> None:
    # The same position, and an engine line that has Nxf6+ cost the plain bar: the search's own
    # line is not what the opponent would play, so its refutation takes nothing off the board.
    board = chess.Board(_WON_BACK_FEN)
    backed = [EngineLine(pv=("e4f6", "g7f6"), cp=0, mate=None)]
    es_before = _black_es(0) + THREAT_ES_DROP + _EPS
    assert classify_threat(board, es_before, backed).moves == ("e4f6",)
    # The exemption off: the win is looked at and leaves, and the line alone is a near line.
    unspared = replace(DEFAULT_RULES, confirm_spares_engine_lines=False)
    assert classify_threat(board, es_before, backed, unspared).verdict == "unclear"


def test_a_win_whose_line_cannot_be_replayed_is_not_looked_at() -> None:
    # A made-up win with a line that is not legal on the board: nothing to confirm, it stays.
    board = chess.Board(_WON_BACK_FEN)
    assert classify_threat(board, _ANY_ES, [], material=_forced("e4f6")).moves == ("e4f6",)


def test_forces_win_says_when_the_node_cap_ended_it() -> None:
    board = null_move_board(chess.Board(_FORK_FEN))
    assert forces_win(board) == "wins"
    assert forces_win(board, node_cap=1) == "capped"
    # A quiet position: no move forces anything.
    assert forces_win(chess.Board()) == "holds"


# --- Rule round 5 (Phase 282 D-10): the three findings of the Phase 273 close review. ---


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "mate-tier" in e["tags"]], ids=lambda e: e["id"]
)
def test_mate_tier_entry_needs_g3(entry: dict[str, Any]) -> None:
    # G3: next to a forced mate the fastest mate alone is the key. Each entry carries the key the
    # rules gave without it.
    expected = entry["expected"]
    graded = (expected["verdict"], expected["moves"], expected.get("smaller", []))
    assert _key_and_smaller(entry, DEFAULT_RULES) == graded
    before = entry["without_mate_tier"]
    without = _key_and_smaller(entry, replace(DEFAULT_RULES, mate_sets_tier=False))
    assert without == ("threat", before["moves"], before["smaller"])
    assert without != graded


def test_a_slower_mate_in_the_fixture_is_a_delay() -> None:
    entry = next(e for e in _ENTRIES if "slower-mate" in e["tags"])
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
    )
    mates = {line.move: line for line in verdict.lines if line.mate_ply is not None and line.forced}
    key, slower = mates["b3b7"], mates["c6b7"]
    assert (key.kind, key.delay, key.mate_ply) == ("threat", False, 0)
    assert (slower.kind, slower.delay) == ("near", True)
    assert slower.mate_ply is not None and slower.mate_ply > 0


def test_a_capped_confirmation_makes_the_verdict_incomplete() -> None:
    # G2: Nc7+ is in the key by the search alone, so D-72 looks one step deeper. With a node cap
    # that ends that look at once there is no answer: the move stays and the verdict says so.
    board = chess.Board(_FORK_FEN)
    material = forced_wins(null_move_board(board))
    assert material.complete
    capped = replace(DEFAULT_RULES, material_node_cap=1)
    verdict = classify_threat(board, _ANY_ES, [], capped, material)
    assert "b5c7" in verdict.moves
    assert "b5c7" in verdict.unconfirmed
    assert not verdict.complete
    # The rules before round 5: the same key, called complete.
    silent = classify_threat(
        board, _ANY_ES, [], replace(capped, confirm_cap_incomplete=False), material
    )
    assert silent.moves == verdict.moves
    assert (silent.complete, silent.unconfirmed) == (True, ())
    # With the registry's cap the confirmation finishes.
    confirmed = classify_threat(board, _ANY_ES, [], material=material)
    assert (confirmed.complete, confirmed.unconfirmed) == (True, ())


def test_a_capped_win_that_left_the_key_does_not_count() -> None:
    # Only a capped win still in the key leaves the key uncertain: with a mate on the board the
    # material wins are out of the key (G3) and nothing is confirmed at all.
    board = chess.Board(_FORK_FEN)
    found = forced_wins(null_move_board(board))
    material = MaterialSearch(
        wins=(*found.wins, ForcedWin("h2h3", 0, 0, ("h2h3",))), complete=True, nodes=found.nodes
    )
    verdict = classify_threat(
        board, _ANY_ES, [], replace(DEFAULT_RULES, material_node_cap=1), material
    )
    assert verdict.moves == ("h2h3",)
    assert (verdict.complete, verdict.unconfirmed) == (True, ())


class _OneLineSearch:
    """An engine stub: one flat line per legal move."""

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[:multipv]]


@pytest.mark.asyncio
async def test_an_unconfirmed_key_asks_no_question(monkeypatch: pytest.MonkeyPatch) -> None:
    # The stated rule for G2: the drill asks no question whose key is not certain, as with the
    # main search's cap.
    board = chess.Board(_FORK_FEN)
    asked = await threat_search.grade_question(board, 0.5, _OneLineSearch())
    assert asked is not None and asked.verdict.complete

    def capped(*args: Any, **kwargs: Any) -> ThreatVerdict:
        rules = replace(DEFAULT_RULES, material_node_cap=1)
        return classify_threat(args[0], args[1], args[2], rules, kwargs["material"])

    monkeypatch.setattr(threat_search, "classify_threat", capped)
    assert await threat_search.grade_question(board, 0.5, _OneLineSearch()) is None


def _mirror_win(win: ForcedWin) -> ForcedWin:
    return replace(
        win,
        move=mirror_uci(win.move),
        pv=tuple(mirror_uci(uci) for uci in win.pv),
        captures=tuple(
            (chess.square_name(chess.square_mirror(chess.parse_square(square))), ply)
            for square, ply in win.captures
        ),
    )


@pytest.mark.parametrize("entry", _CHEAP, ids=[e["id"] for e in _CHEAP])
def test_the_mirrored_position_gets_the_mirrored_search_and_key(entry: dict[str, Any]) -> None:
    # One test for G1 and AC-4, because both need the same fresh search of the mirrored position
    # and that search is nearly all of the cost.
    # G1: with colours swapped the material search finds the same wins in the same order, with
    # mirrored lines and profiles, node for node.
    recorded = _recorded_material(entry)
    mirrored = mirror_item(entry)
    mirrored_board = chess.Board(mirrored["fen"])
    material = forced_wins(null_move_board(mirrored_board))
    assert material.wins == tuple(_mirror_win(win) for win in recorded.wins)
    assert (material.complete, material.nodes) == (recorded.complete, recorded.nodes)
    # AC-4: the whole verdict on that search, the deeper confirmation included.
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=recorded,
        scores=_scores(entry),
        scores_es_before=entry.get("scores_es_before"),
        defences=_defences(entry),
    )
    mirror = classify_threat(
        mirrored_board,
        mirrored["es_before"],
        _lines(mirrored),
        material=material,
        scores=_scores(mirrored),
        scores_es_before=mirrored.get("scores_es_before"),
        defences=_defences(mirrored),
    )
    assert mirror_difference(verdict, mirror) is None


# The close review's case for G1: as recorded the key was Nd6, and with colours swapped Bxd7.
_G1_ENTRY = "overlay-18-retreat-forces-a-pawn"


def test_the_move_generators_order_is_not_colour_symmetric() -> None:
    # The rules before round 5, on the review's own position: the search and its mirror return
    # different lines, which is what the delay, trade and parry tests then read.
    entry = next(e for e in _ENTRIES if e["id"] == _G1_ENTRY)
    board = chess.Board(entry["fen"])
    plain = forced_wins(null_move_board(board), symmetric_order=False)
    mirror = forced_wins(null_move_board(board.mirror()), symmetric_order=False)
    assert mirror.wins != tuple(_mirror_win(win) for win in plain.wins)
    # With the fixed order they are the same search.
    fixed = forced_wins(null_move_board(board))
    assert forced_wins(null_move_board(board.mirror())).wins == tuple(
        _mirror_win(win) for win in fixed.wins
    )


def test_the_exchange_takes_the_same_attacker_first_with_colours_swapped() -> None:
    # Two queens attack the queen on d5, one of them with a bishop behind it, and two rooks guard
    # it. Which queen goes first decides when the bishop joins: the queen on d1 first nets 1, the
    # one on b3 first nets 5. By square order the position took d1 first and its mirror image b6
    # (the mirrored b3); the count now starts from the capturing side's own back rank.
    board = chess.Board("3r3k/3r4/8/3q4/8/1Q6/B7/3Q2K1 w - - 0 1")
    assert capture_gain(board, chess.D5, chess.WHITE) == 1
    assert capture_gain(board.mirror(), chess.D4, chess.BLACK) == 1
    for fen in (entry["fen"] for entry in _CHEAP):
        position = chess.Board(fen)
        for square in chess.scan_forward(position.occupied):
            for side in (chess.WHITE, chess.BLACK):
                assert capture_gain(position, square, side) == capture_gain(
                    position.mirror(), chess.square_mirror(square), not side
                )


# ---------------------------------------------------------------------------
# Rule round 6 (Phase 282 D-45, D-46)
# ---------------------------------------------------------------------------

_NO_VETO = replace(DEFAULT_RULES, veto_cost=None)
_BEFORE_D46 = replace(DEFAULT_RULES, bigger_win_no_delay=False)


def _entry(entry_id: str) -> dict[str, Any]:
    return next(e for e in _ENTRIES if e["id"] == entry_id)


@pytest.mark.parametrize(
    "entry", [e for e in _ENTRIES if "engine-veto" in e["tags"]], ids=lambda e: e["id"]
)
def test_engine_veto_entry_needs_d45(entry: dict[str, Any]) -> None:
    assert _key(entry, _NO_VETO) != (entry["expected"]["verdict"], entry["expected"]["moves"])


def test_bigger_win_entry_needs_d46() -> None:
    assert _key(_entry("anchor-246976-43-lead1"), _BEFORE_D46) == ("threat", ["c3f6"])


# White to move passes; Black's rook takes the loose knight on d4 (pays 3, no mate behind it).
_ROOK_TAKES_KNIGHT = "3r2k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1"


def _cp_for_cost(cost: float) -> int:
    """The white-POV centipawns at which a Black move costs White `cost` from an even position."""
    return next(
        cp for cp in range(-1000, 1000) if 0.5 - (player_es(cp, None, chess.WHITE) or 0) <= cost
    )


def _veto_verdict(
    move: str,
    cost: float,
    material: MaterialSearch | None = None,
    rules: GraderRules = DEFAULT_RULES,
) -> ThreatVerdict:
    score = EngineLine((move, "g1f1"), _cp_for_cost(cost), None)
    return classify_threat(
        chess.Board(_ROOK_TAKES_KNIGHT), 0.5, [], rules, material=material, scores=[score]
    )


def test_a_paying_capture_is_vetoed_only_below_the_bar() -> None:
    kept = _veto_verdict("d8d4", THREAT_VETO_COST + 0.01)
    assert kept.moves == ("d8d4",)
    assert kept.unscored == ()
    gone = _veto_verdict("d8d4", THREAT_VETO_COST - 0.01)
    assert (gone.verdict, gone.moves) == ("none", ())


def _quiet_win(mate_ply: int | None = None) -> MaterialSearch:
    win = ForcedWin(
        move="g8f8", pv=("g8f8",), material=1, mate_ply=mate_ply, gains=(1, 1, 1, 1), captures=()
    )
    return MaterialSearch(wins=(win,), complete=True, nodes=1)


def test_a_search_win_is_vetoed_below_the_noise_and_a_mate_never() -> None:
    # The king move stands for any quiet win of the material search. Rxd4 pays too and stays. Rule
    # round 10 would ask the engine's line for the made-up pawn.
    rules = replace(DEFAULT_RULES, small_win_needs_proof=False)
    assert "g8f8" in _veto_verdict("g8f8", THREAT_VETO_COST + 0.01, _quiet_win(), rules).moves
    assert "g8f8" not in _veto_verdict("g8f8", THREAT_VETO_COST - 0.01, _quiet_win()).moves
    assert _veto_verdict("g8f8", -0.4, _quiet_win(mate_ply=2)).moves == ("g8f8",)


def test_a_refuted_move_keeps_the_engines_line_for_the_solution() -> None:
    entry = _entry("anchor-1103236-24-lead1")
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
        scores=_scores(entry),
        scores_es_before=entry.get("scores_es_before"),
    )
    refuted = [line for line in verdict.lines if line.refuted]
    assert [(line.move, line.kind, line.forced) for line in refuted] == [("g7g5", "quiet", False)]
    assert refuted[0].pv == tuple(entry["scores"][0]["pv"])
    assert len(refuted[0].pv) > 1
    assert refuted[0].gain is not None and refuted[0].gain < THREAT_VETO_COST


def test_a_key_move_shows_the_engines_line_once_it_is_scored() -> None:
    # The material search's own line can hold any reply that loses as much within its horizon.
    entry = _entry("seed-88")
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
        scores=_scores(entry),
        scores_es_before=entry.get("scores_es_before"),
        # Rule round 10 takes dxc4 out: the engine's line gives the pawn back.
        rules=replace(DEFAULT_RULES, small_win_needs_proof=False),
    )
    scored = {line["pv"][0]: tuple(line["pv"]) for line in entry["scores"]}
    kept = next(line for line in verdict.lines if line.move == "d5c4")
    assert (kept.kind, kept.pv, kept.refuted) == ("threat", scored["d5c4"], False)


class _ScriptedSearch:
    """Scores the position after one move by that move and the question itself as level (or
    `base_cp`); no line at all with `fails`."""

    def __init__(
        self, board: chess.Board, cps: dict[str, int], fails: bool = False, base_cp: int | None = 0
    ) -> None:
        null_board = null_move_board(board)
        self.cps: dict[str, int | None] = {board.epd(): base_cp}
        self.deep: list[bool] = []
        self.fails = fails
        self.calls = 0
        for move, cp in cps.items():
            after = null_board.copy(stack=False)
            after.push(chess.Move.from_uci(move))
            self.cps[after.epd()] = cp

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        self.calls += 1
        self.deep.append(deep)
        if self.fails:
            return None
        cp = self.cps[board.epd()]
        if cp is None:
            return None
        return [PvLine(cp=cp, mate=None, pv=("g1f1",))]


@pytest.mark.asyncio
async def test_the_veto_searches_only_the_unscored_key_moves() -> None:
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    search = _ScriptedSearch(board, {"d8d4": 400})
    verdict = await threat_search.grade_with_veto(board, 0.5, [], _NO_WINS, search)
    assert verdict is not None and verdict.verdict == "none"
    # The move and the question itself, both at the veto's budget (D-48).
    assert search.deep == [True, True]
    # A move the engine's lines hold has its score: no search.
    lines = [EngineLine(("d8d4",), -300, None)]
    verdict = await threat_search.grade_with_veto(board, 0.5, lines, _NO_WINS, search)
    assert verdict is not None and verdict.moves == ("d8d4",)
    assert search.calls == 2


@pytest.mark.asyncio
async def test_the_veto_compares_two_searches_of_the_same_depth() -> None:
    # D-48: the shallow ES before the question was off by up to 0.08, more than the bar.
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    after = _cp_for_cost(THREAT_VETO_COST - 0.02)
    level = await threat_search.grade_with_veto(
        board, 0.5, [], _NO_WINS, _ScriptedSearch(board, {"d8d4": after})
    )
    assert level is not None and level.verdict == "none"
    deep = await threat_search.grade_with_veto(
        board, 0.5, [], _NO_WINS, _ScriptedSearch(board, {"d8d4": after}, base_cp=after)
    )
    assert deep is not None and deep.moves == ("d8d4",)
    assert deep.lines[0].gain == pytest.approx(0)


@pytest.mark.asyncio
@pytest.mark.parametrize("deep", [False, True])
async def test_the_vetos_searches_are_deeper_and_start_from_a_cleared_hash(
    monkeypatch: pytest.MonkeyPatch, deep: bool
) -> None:
    seen: list[dict[str, Any]] = []

    async def engine_call(board: chess.Board, **kwargs: Any) -> list[PvLine]:
        seen.append(kwargs)
        return []

    monkeypatch.setattr(threat_search.engine, "analyse_multipv_lines", engine_call)
    await threat_search.shared_pool_search(chess.Board(), 1, deep=deep)
    nodes = THREAT_VETO_NODES if deep else THREAT_SEARCH_NODES
    assert (seen[0]["nodes"], seen[0]["fresh_hash"]) == (nodes, deep)


@pytest.mark.asyncio
async def test_the_vetos_searches_do_not_see_the_moves_before_the_question() -> None:
    # The drill's board carries its game, the analysis board's comes from a FEN: one score for both.
    board = chess.Board("3r2k1/5ppp/8/8/3N4/8/5PPP/6K1 w - - 0 1")
    for uci in ("h2h3", "g8h8", "g1h1", "h8g8", "h1g1", "g8f8"):
        board.push(chess.Move.from_uci(uci))
    stacks: list[int] = []

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        stacks.append(len(board.move_stack))
        return [PvLine(cp=0, mate=None, pv=())]

    verdict = await threat_search.grade_with_veto(board, 0.5, [], _NO_WINS, search)
    assert verdict is not None and verdict.moves == ("d8d4",)
    assert sorted(stacks) == [0, 1]  # the question itself, and the position after the one move


@pytest.mark.asyncio
async def test_a_failed_search_of_the_question_gives_no_verdict() -> None:
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    search = _ScriptedSearch(board, {"d8d4": 0}, base_cp=None)
    assert await threat_search.grade_with_veto(board, 0.5, [], _NO_WINS, search) is None


@pytest.mark.asyncio
async def test_a_failed_veto_search_gives_no_verdict() -> None:
    # An unchecked key must not be stored by the drill nor cached by the analysis board.
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    search = _ScriptedSearch(board, {}, fails=True)
    assert await threat_search.grade_with_veto(board, 0.5, [], _NO_WINS, search) is None


@pytest.mark.asyncio
async def test_a_move_that_comes_in_for_a_vetoed_one_is_scored_too() -> None:
    # `anchor-1913353-44-lead4`'s case: once the captures are out, a move below them is the key.
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    win = replace(_quiet_win().wins[0], material=1)
    material = MaterialSearch(wins=(win,), complete=True, nodes=1)
    rook = ForcedWin(
        move="d8d4", pv=("d8d4",), material=3, mate_ply=None, gains=(3, 3, 3, 3), captures=()
    )
    material = replace(material, wins=(rook, win))
    search = _ScriptedSearch(board, {"d8d4": 400, "g8f8": 400})
    verdict = await threat_search.grade_with_veto(board, 0.5, [], material, search)
    assert verdict is not None and verdict.verdict == "none"
    # Two moves, and the question itself once.
    assert search.calls == 3


@pytest.mark.asyncio
async def test_a_dropped_question_is_not_searched() -> None:
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    search = _ScriptedSearch(board, {"d8d4": 400})
    capped = MaterialSearch(wins=(), complete=False, nodes=1)
    verdict = await threat_search.grade_with_veto(
        board, 0.5, [], capped, search, need_complete=True
    )
    assert verdict is not None and not verdict.complete
    assert search.calls == 0


@pytest.mark.asyncio
async def test_a_move_that_ends_the_game_in_a_draw_needs_no_search() -> None:
    # Kxb2 takes the last pawn: bare kings. The engine has no line for a finished game, and
    # "no line" would read as a failed search and give no verdict for good.
    null_board = chess.Board("8/8/8/8/8/k7/1P6/3K4 b - - 0 1")
    search = _ScriptedSearch(chess.Board(_ROOK_TAKES_KNIGHT), {}, fails=True)
    line = await threat_search.search_move(null_board, "a3b2", search)
    assert line == EngineLine(("a3b2",), 0, None)
    assert search.calls == 0


@pytest.mark.asyncio
async def test_a_move_is_searched_once_at_most(monkeypatch: pytest.MonkeyPatch) -> None:
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    search = _ScriptedSearch(board, {"d8d4": 0})

    def stuck(*_: Any, **__: Any) -> ThreatVerdict:
        return ThreatVerdict("threat", ("d8d4",), (), unscored=("d8d4",))

    monkeypatch.setattr(threat_search, "classify_threat", stuck)
    verdict = await threat_search.grade_with_veto(board, 0.5, [], _NO_WINS, search)
    assert verdict is not None
    assert search.calls == 2


class _CountingSearch:
    """Level scores; records how many searches run at the same time."""

    def __init__(self) -> None:
        self.calls = self.running = self.most = 0

    async def __call__(
        self, board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        self.calls += 1
        self.running += 1
        self.most = max(self.most, self.running)
        await asyncio.sleep(0)
        self.running -= 1
        return [PvLine(cp=0, mate=None, pv=())]


@pytest.mark.asyncio
async def test_the_veto_never_fills_the_engine_pool() -> None:
    # Close review: a position with seventeen unscored key moves put seventeen jobs on the shared
    # pool for one visit of the analysis board.
    board = chess.Board(_ROOK_TAKES_KNIGHT)
    moves = [move.uci() for move in null_move_board(board).legal_moves][:8]
    wins = tuple(replace(_quiet_win().wins[0], move=move, pv=(move,), material=3) for move in moves)
    material = MaterialSearch(wins=wins, complete=True, nodes=1)
    search = _CountingSearch()
    verdict = await threat_search.grade_with_veto(board, 0.5, [], material, search)
    assert verdict is not None and verdict.unscored == ()
    assert search.calls > len(moves)
    assert search.most == threat_search.VETO_SEARCH_CONCURRENCY
    # A live request stops at its limit; the moves past it stay in the key, unchecked.
    bounded = _CountingSearch()
    verdict = await threat_search.grade_with_veto(board, 0.5, [], material, bounded, max_searches=3)
    assert verdict is not None and verdict.unscored
    assert bounded.calls == 4  # three moves and the question itself


def _smaller_before_the_veto(entry: dict[str, Any], rules: GraderRules) -> ThreatVerdict:
    return classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        rules,
        _recorded_material(entry),
    )


def test_a_smaller_threat_is_scored_after_the_key_and_vetoed() -> None:
    # D-47: next to the mate cxb2+, Qxh3 takes a pawn and loses ground. It earned a point.
    entry = _entry("anchor-419540-64")
    before = _smaller_before_the_veto(entry, DEFAULT_RULES)
    assert (before.smaller, before.unscored) == (("d3h3",), ("d3h3",))
    assert (
        _smaller_before_the_veto(entry, replace(DEFAULT_RULES, veto_smaller=False)).unscored == ()
    )
    assert _key_and_smaller(entry, DEFAULT_RULES) == ("threat", ["c3b2"], [])
    # With both kinds open the key comes first: a live request with a limit checks it first.
    both = _smaller_before_the_veto(
        {**entry, "es_before": 0.5, "lines": [], **_PIECE_AND_PAWN}, DEFAULT_RULES
    )
    assert both.unscored == ("e5f4", *both.smaller)
    assert set(both.smaller) == {"e5d4", "d8d4"}


# Overlay review 9 (game 3257942, ply 9): the e5 pawn takes the bishop on f4 or the pawn on d4.
_PIECE_AND_PAWN: dict[str, Any] = {
    "fen": "rnbqk2r/ppp1ppbp/5np1/4p3/3P1B2/2N5/PPP2PPP/R2QKBNR w KQkq - 0 6",
    "material": {"wins": [], "complete": True, "nodes": 0},
}


# ---------------------------------------------------------------------------
# Rule round 10 (the Disagree reports, reports/threat-check/disagree-reports.md)
# ---------------------------------------------------------------------------

_BEFORE_ROUND_10 = replace(DEFAULT_RULES, close_win_margin=None, small_win_needs_proof=False)


def _line_of(entry: dict[str, Any], move: str, rules: GraderRules = DEFAULT_RULES) -> GradedLine:
    verdict = classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        rules,
        _recorded_material(entry),
        _scores(entry),
        entry.get("scores_es_before"),
        _defences(entry),
    )
    return next(line for line in verdict.lines if line.move == move)


@pytest.mark.parametrize(
    ("entry_id", "arrow"),
    [("report-5-chained-delay", "f7f6"), ("report-22-rook-either-way", "g5f4")],
)
def test_a_win_as_strong_as_the_key_earns_points_and_changes_no_key(
    entry_id: str, arrow: str
) -> None:
    entry = _entry(entry_id)
    assert _line_of(entry, arrow).close
    assert not _line_of(entry, arrow).smaller
    assert not _line_of(entry, arrow, _BEFORE_ROUND_10).close
    assert _key_and_smaller(entry, DEFAULT_RULES) == _key_and_smaller(entry, _BEFORE_ROUND_10)


@pytest.mark.parametrize("entry_id", ["report-5-chained-delay", "report-22-rook-either-way"])
def test_only_a_win_near_the_keys_cost_is_close(entry_id: str) -> None:
    entry = _entry(entry_id)
    key = max(
        line.gain or 0.0
        for line in classify_threat(
            chess.Board(entry["fen"]),
            entry["es_before"],
            _lines(entry),
            material=_recorded_material(entry),
        ).lines
        if line.kind == "threat"
    )
    move = entry["expected"]["close"][0]
    gap = key - (_line_of(entry, move).gain or 0.0)
    assert _line_of(entry, move, replace(DEFAULT_RULES, close_win_margin=gap + _EPS)).close
    if gap > 0:
        assert not _line_of(entry, move, replace(DEFAULT_RULES, close_win_margin=gap - _EPS)).close


def test_a_pawn_that_a_good_defence_holds_is_a_near_threat() -> None:
    """Report 10: both answers count on the question, "No threat" among them."""
    entry = _entry("report-10-pawn-held")
    assert _key(entry, _BEFORE_ROUND_10) == ("threat", ["f3g5"])
    assert _key(entry, DEFAULT_RULES) == ("unclear", ["f3g5"])


def _with_defences(entry: dict[str, Any], defences: dict[str, Any]) -> ThreatVerdict:
    return classify_threat(
        chess.Board(entry["fen"]),
        entry["es_before"],
        _lines(entry),
        material=_recorded_material(entry),
        defences=defences,
    )


def test_a_contested_pawn_win_counts_until_its_defences_are_known() -> None:
    """The engine's own line only raises the doubt: the pawn win stays in the key, and the caller is
    told to search the defences. Nor do defences that all lose the pawn take it out."""
    entry = _entry("report-10-pawn-held")
    unknown = _with_defences(entry, {})
    assert (unknown.verdict, unknown.moves) == ("threat", ("f3g5",))
    assert unknown.contested == ("f3g5",)
    # Black lets h7 go and White retreats: the line ends a pawn up for White.
    loses = EngineLine(("d7d6", "h3h7", "g7f8", "h7h4", "f8g7", "h4h3"), 90, None)
    settled = _with_defences(entry, {"f3g5": [loses]})
    assert (settled.verdict, settled.contested) == ("threat", ())


def test_a_defence_that_costs_too_much_does_not_hold_the_pawn() -> None:
    entry = _entry("report-10-pawn-held")
    loses = EngineLine(("d7d6", "h3h7", "g7f8", "h7h4", "f8g7", "h4h3"), 0, None)
    holds = _defences(entry)["f3g5"][0].pv
    # Black is the player: White's centipawns are what the defence costs.
    es_even = player_es(0, None, chess.BLACK) or 0.0
    near = next(cp for cp in range(200) if es_even - (player_es(cp, None, chess.BLACK) or 0) > 0.05)
    good = _with_defences(entry, {"f3g5": [loses, EngineLine(holds, near - 1, None)]})
    assert good.verdict == "unclear"
    bad = _with_defences(entry, {"f3g5": [loses, EngineLine(holds, near, None)]})
    assert bad.verdict == "threat"


async def test_the_caller_searches_the_defences_of_a_contested_move() -> None:
    entry = _entry("report-10-pawn-held")
    question = chess.Board(entry["fen"])
    after = null_move_board(question)
    after.push(chess.Move.from_uci("f3g5"))
    asked: list[tuple[str, int, bool]] = []

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        asked.append((board.epd(), multipv, deep))
        return [
            PvLine(cp=r["cp"], mate=r["mate"], pv=tuple(r["pv"])) for r in entry["defences"]["f3g5"]
        ]

    async def grade(
        search: threat_search.SearchFn, limit: int | None = None
    ) -> ThreatVerdict | None:
        lines, material = _lines(entry), _recorded_material(entry)
        return await threat_search.grade_with_veto(
            question, entry["es_before"], lines, material, search, max_searches=limit
        )

    verdict = await grade(search)
    assert verdict is not None and (verdict.verdict, verdict.contested) == ("unclear", ())
    assert asked == [(after.epd(), FORCED_LOSS_DEFENCES, True)]
    # A live request that has spent its searches keeps the move in the key.
    capped = await grade(search, 0)
    assert capped is not None and capped.verdict == "threat"

    async def failing(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        return None

    assert await grade(failing) is None


def test_a_win_a_good_defence_holds_leaves_the_key_of_report_17() -> None:
    """Rxa1 stays, though it is only a trade (Qxd2 takes a bishop back, and was no capture before the
    pass: Qe7 mates). A rule for that changed 1 of 8,126 stored questions and was taken out again."""
    entry = _entry("report-17-one-real-threat")
    assert _key(entry, _BEFORE_ROUND_10) == ("threat", ["d2b4", "d2f4", "e1a1"])
    assert _key(entry, DEFAULT_RULES) == ("threat", ["d2f4", "e1a1"])
    # The win a good defence holds is a near-threat with the engine's line, not a refuted move.
    held = _line_of(entry, "d2b4")
    assert (held.kind, held.refuted, held.forced) == ("near", False, False)


def test_a_held_win_stays_when_it_costs_more_than_the_threats_beside_it() -> None:
    """Owner's spot-check of round 10: the engine's best move left the key by the doubt, and a move
    that costs the player nothing stayed in it."""
    entry = _entry("spot-check-strongest-move-stays")
    assert _is_held(null_move_board(chess.Board(entry["fen"])), "d8d3", 1, _defences(entry)["d8d3"])
    assert _key(entry, DEFAULT_RULES) == ("threat", ["c5d3", "d8d3"])


@pytest.mark.parametrize(
    ("left", "strongest"),
    [
        ({"b2b3": 0.1 - HELD_STAYS_ES_MARGIN - _EPS}, "a2a3"),
        # About as strong: a tie decides nothing (window 4292, Bxe2 beside Bxa2).
        ({"b2b3": 0.1 - HELD_STAYS_ES_MARGIN + _EPS}, None),
        ({"b2b3": 0.0, "c2c3": 0.2}, None),
        # Not scored yet: the caller searches it first.
        ({"b2b3": None}, None),
        # No threat left: the question is unclear, and the held move counts there.
        ({}, None),
    ],
)
def test_a_held_win_is_compared_with_every_threat_left(
    left: dict[str, float | None], strongest: str | None
) -> None:
    line = _line_of(_entry("report-22-rook-either-way"), "e8e1")
    graded = [replace(line, move=move, kind="threat") for move in left]
    costs = {"a2a3": 0.1, "h2h3": 0.02} | {m: cost for m, cost in left.items() if cost is not None}
    played = {move: (cost, (move,)) for move, cost in costs.items()}
    assert _strongest_held(graded, {"a2a3", "h2h3"}, set(), played) == strongest
    # A threat that is in doubt itself is settled first (window 4539).
    assert _strongest_held(graded, {"a2a3", "h2h3"}, set(left), played) is None


def test_a_bigger_search_win_is_never_contested() -> None:
    """The owner's key of `anchor-404989-117`: b7 queens in a won pawn ending, past the end of the
    engine's line. Only wins of the smallest size are checked."""
    win = replace(_quiet_win().wins[0], material=8, gains=(0, 0, 0, 8))
    kept = _veto_verdict("g8f8", 0.0, MaterialSearch(wins=(win,), complete=True, nodes=1))
    assert "g8f8" in kept.moves
    assert kept.contested == ()


def test_a_win_is_close_to_the_costliest_key_move_of_either_test() -> None:
    """Review of round 10: only the material search's key moves were looked at. Next to a key move
    that the engine test alone puts there, and that costs far more, Qxf4 is not as strong."""
    entry = _entry("report-22-rook-either-way")
    lines = [line for line in entry["lines"] if line["pv"][0] != "g5d8"]
    engine_only = {"pv": ["g5d8"], "cp": None, "mate": -9}
    changed = {**entry, "lines": [engine_only, *lines]}
    assert _line_of(changed, "g5d8").kind == "threat"
    assert not _line_of(changed, "g5d8").forced
    assert _line_of(entry, "g5f4").close
    assert not _line_of(changed, "g5f4").close
