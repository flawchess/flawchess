"""Grade the Threat Check rule candidates against the owner's labels and the recordings (Phase 273).

The rules of D-69 and D-70 come from the overlay review
(`.planning/phases/273-threat-check-mvp/overlay-review.md`) and are switches on `GraderRules`. Three
readings per variant, all from the committed recordings (no engine), each against the registry:

- the 24 key labels of the second spot-check sheet (R5): the key the owner asked for, exactly;
- the first sheet: the 43 verdict labels and the seven positions where the owner named the key;
- the recorded questions: verdict changes, changed keys, and anchors whose game reply is in the key.

With ``--sheet`` it prints a spot-check sheet instead: every recorded question whose key or verdict
one variant changes, with the graded lines before and after and an empty label line. A variant
named "before ..." or "without: ..." is the older rule, so its sheet reads from the variant to the
registry.

Rule round 5 (Phase 282 D-10) changed the order the material search tries equal moves in, so the
rules before it need a recording of their own (not committed; two and a half minutes to make):

    D=reports/threat-check/data
    uv run python scripts/threat_check/record_material.py --generation-order \\
        $D/seed_lines.json.gz $D/anchor_lines.json.gz $D/leadin_lines.json.gz \\
        --out temp/threat-check/round5/material_wins_before.json.gz

With ``--mirror`` it checks colour symmetry (AC-4 of Phase 282): every recorded question and every
fixture entry is graded again with colours swapped, under a fresh material search, and must get the
mirrored verdict, key, smaller threats and completeness.

Usage:
    uv run python scripts/threat_check/measure_rules.py
    uv run python scripts/threat_check/measure_rules.py --sheet "before D-73"
    uv run python scripts/threat_check/measure_rules.py --sheet "before round 5" \\
        --material-before temp/threat-check/round5/material_wins_before.json.gz
    uv run python scripts/threat_check/measure_rules.py --mirror
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402

from app.services.threat_grader import (  # noqa: E402
    DEFAULT_RULES,
    GradedLine,
    GraderRules,
    ThreatVerdict,
    classify_threat,
    null_move_board,
)
from scripts.threat_check import calibrate  # noqa: E402
from scripts.threat_check.calibrate import (  # noqa: E402
    BEFORE_D72,
    BEFORE_D73,
    BEFORE_ROUND_5,
    Item,
    grade,
    is_asked,
    recorded,
    san_move,
)

_DATA = _REPO_ROOT / "reports" / "threat-check" / "data"
_SHEET = _REPO_ROOT / "reports" / "threat-check" / "material-search-spotcheck-2026-12-05.md"
_FIXTURE = _REPO_ROOT / "tests" / "fixtures" / "threat_check" / "grader_fixture.json"

# The rules before D-69 and with one of its four rules off at a time; `engine_delay` is the
# candidate D-69 left out. The report of 2026-12-10 graded the same switches from the other side
# (the rules before D-69 as the baseline, its "margin on D-63's bar" candidate was not kept).
# D-70 (paying captures) came after D-69, D-72 (round 3 of the overlay review) after D-70 and D-73
# (round 4) after D-72, so
# each "before" has the later rules off as well.
BEFORE_D70 = replace(BEFORE_D72, paying_captures=False)
BEFORE_D69 = replace(
    BEFORE_D70,
    delay_exempt_needs_cost=False,
    same_pieces_outrank=False,
    capture_plain_bar=False,
    parry_forced=False,
)
VARIANTS: dict[str, GraderRules] = {
    "registry (round 5)": DEFAULT_RULES,
    "before round 5": BEFORE_ROUND_5,
    "without: symmetric move order (G1)": replace(DEFAULT_RULES, symmetric_order=False),
    "without: confirmation cap is incomplete (G2)": replace(
        DEFAULT_RULES, confirm_cap_incomplete=False
    ),
    "without: a mate sets the tier (G3)": replace(DEFAULT_RULES, mate_sets_tier=False),
    "before D-73": BEFORE_D73,
    "without: a parry a move later is a parry": replace(DEFAULT_RULES, parry_a_move_later=False),
    "without: a trade reads the search line": replace(DEFAULT_RULES, trade_reads_line=False),
    "without: a parry takes away any capture": replace(DEFAULT_RULES, parry_any_capture=False),
    "without: a delay of a delay is a delay": replace(DEFAULT_RULES, delay_of_a_delay=False),
    "before D-72": BEFORE_D72,
    "without: trade first is a delay": replace(DEFAULT_RULES, trade_first_delay=False),
    "without: search wins confirmed deeper": replace(DEFAULT_RULES, confirm_search_wins=False),
    "without: confirmation spares engine lines": replace(
        DEFAULT_RULES, confirm_spares_engine_lines=False
    ),
    "before D-70: no paying captures": BEFORE_D70,
    "without: capture minus what it unguards": replace(
        DEFAULT_RULES, capture_minus_unguarded=False
    ),
    "without: unconfirmed capture sets no tier": replace(
        DEFAULT_RULES, capture_tier_needs_search=False
    ),
    "before D-69": BEFORE_D69,
    "without: delay exempt needs cost": replace(DEFAULT_RULES, delay_exempt_needs_cost=False),
    "without: same pieces outrank": replace(DEFAULT_RULES, same_pieces_outrank=False),
    "without: capture at the plain bar": replace(DEFAULT_RULES, capture_plain_bar=False),
    "without: parry on forced wins": replace(DEFAULT_RULES, parry_forced=False),
    "with: engine line delays a win": replace(DEFAULT_RULES, engine_delay=True),
}
_LICHESS = "https://lichess.org/analysis/standard/"
_SHEET_LINE_PLIES = 7

# First sheet: the positions where the owner's label names the whole key (sheet numbers 25, 27,
# 29, 30, 33, 35, 42).
NAMED_KEYS: dict[str, frozenset[str]] = {
    "anchor-2227134-65-lead4": frozenset({"Bxg5"}),
    "seed-463": frozenset({"Bxa2"}),
    "anchor-268620-47": frozenset({"Rxe6", "Bxb5"}),
    "seed-1432": frozenset({"Bd5", "Qg3"}),
    "seed-664": frozenset({"cxb6"}),
    "seed-1295": frozenset({"Rxg7", "d5"}),
    "anchor-404989-117": frozenset({"b7"}),
}
_LABEL_VERDICT = {"t": "threat", "n": "none", "u": "unclear"}

_FIRST_HEAD = re.compile(r"^### (\d+)\. `([^`]+)`", re.M)
_R5_HEAD = re.compile(r"^### (R5\.\d+) `([^`]+)`", re.M)
_LABEL = re.compile(r"^Label:[ \t]*([^#\n]*)", re.M)
_DRAFT_KEY = re.compile(r"^Key: .*under the rule \(([^)]*)\)", re.M)
_CALL = re.compile(r"(keep|drop)\s+(.*?)(?=\bkeep\b|\bdrop\b|$)")


def _sections(text: str, head: re.Pattern[str]) -> list[tuple[str, str, str]]:
    """(number, item id, body) for every section whose heading matches `head`."""
    found = list(head.finditer(text))
    ends = [m.start() for m in found[1:]] + [len(text)]
    return [(m[1], m[2], text[m.end() : end]) for m, end in zip(found, ends, strict=True)]


def first_sheet_labels(text: str) -> dict[str, str]:
    """Item id to the verdict the owner labelled (threat / none / unclear)."""
    first = text[: text.index("## Review: regraded")]
    labels: dict[str, str] = {}
    for _, item_id, body in _sections(first, _FIRST_HEAD):
        label = _LABEL.search(body)
        if label and label[1].strip():
            labels[item_id] = _LABEL_VERDICT[label[1].split()[0]]
    return labels


def r5_keys(text: str) -> dict[str, tuple[str, frozenset[str]]]:
    """Item id to (sheet number, the key the owner asked for): the draft rule's key with the
    label's `keep` moves added and its `drop` moves removed."""
    keys: dict[str, tuple[str, frozenset[str]]] = {}
    for number, item_id, body in _sections(text[text.index("## R5.") :], _R5_HEAD):
        draft = _DRAFT_KEY.search(body)
        label = _LABEL.search(body)
        if draft is None or label is None:
            continue
        key = {move.strip() for move in draft[1].split(",")}
        for call, moves in _CALL.findall(label[1]):
            named = {m for m in re.split(r"[,\s]+|\band\b", moves) if m and m != "and"}
            key = key | named if call == "keep" else key - named
        keys[item_id] = (number, frozenset(key))
    return keys


def key_san(item: Item, rules: GraderRules) -> frozenset[str]:
    verdict = grade(item, rules)
    if verdict.verdict != "threat":
        return frozenset()
    board = chess.Board(item["fen"])
    return frozenset(san_move(board, move) for move in verdict.moves)


def _fmt(moves: frozenset[str]) -> str:
    return ", ".join(sorted(moves)) or "(none)"


def report_keys(
    title: str, wanted: dict[str, tuple[str, frozenset[str]]], by_id: dict[str, Item]
) -> None:
    print(f"\n## {title} ({len(wanted)} positions): keys equal to the owner's\n")
    base = {item_id: key_san(by_id[item_id], DEFAULT_RULES) for item_id in wanted}
    for name, rules in VARIANTS.items():
        keys = {item_id: key_san(by_id[item_id], rules) for item_id in wanted}
        right = sum(keys[item_id] == wanted[item_id][1] for item_id in wanted)
        print(f"- {name}: {right} of {len(wanted)}")
        for item_id, (number, key) in wanted.items():
            if keys[item_id] == base[item_id]:
                continue
            mark = "now right" if keys[item_id] == key else "WRONG"
            print(
                f"    {number} {item_id}: {_fmt(base[item_id])} -> {_fmt(keys[item_id])} "
                f"(owner: {_fmt(key)}) {mark}"
            )


def report_verdicts(labels: dict[str, str], by_id: dict[str, Item]) -> None:
    known = {item_id: label for item_id, label in labels.items() if item_id in by_id}
    print(f"\n## First sheet ({len(known)} labelled verdicts): verdicts equal to the label\n")
    base = {item_id: grade(by_id[item_id]).verdict for item_id in known}
    for name, rules in VARIANTS.items():
        verdicts = {item_id: grade(by_id[item_id], rules).verdict for item_id in known}
        right = sum(verdicts[item_id] == known[item_id] for item_id in known)
        print(f"- {name}: {right} of {len(known)}")
        for item_id, label in known.items():
            if verdicts[item_id] != base[item_id]:
                print(f"    {item_id}: {base[item_id]} -> {verdicts[item_id]} (label {label})")


def report_recordings(questions: list[Item], anchors: list[Item]) -> None:
    print(f"\n## Recorded questions ({len(questions)}, {len(anchors)} anchors)\n")
    print(
        "| variant | threat | unclear | none | not asked (cap) | verdict changes | keys changed | moves out | moves in | anchor reply in key | with a smaller threat |"
    )
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for name, rules in VARIANTS.items():
        shares = {"threat": 0, "unclear": 0, "none": 0}
        changes: dict[str, int] = {}
        keys_changed = moves_out = moves_in = smaller = not_asked = 0
        for item in questions:
            old, new = grade(item), grade(item, rules)
            # G2: a verdict that is not complete asks no question in the drill.
            not_asked += not new.complete
            shares[new.verdict] += 1
            smaller += bool(new.smaller)
            if old.verdict != new.verdict:
                step = f"{old.verdict}>{new.verdict}"
                changes[step] = changes.get(step, 0) + 1
            old_key = set(old.moves) if old.verdict == "threat" else set()
            new_key = set(new.moves) if new.verdict == "threat" else set()
            keys_changed += old_key != new_key
            moves_out += len(old_key - new_key)
            moves_in += len(new_key - old_key)
        hits = 0
        for anchor in anchors:
            verdict = grade(anchor, rules)
            reply = (anchor.get("refutation_pv") or "").split(" ")[0]
            hits += verdict.verdict == "threat" and reply in verdict.moves
        steps = ", ".join(f"{step} {count}" for step, count in sorted(changes.items())) or "-"
        print(
            f"| {name} | {shares['threat']} | {shares['unclear']} | {shares['none']} | {not_asked} | {steps} "
            f"| {keys_changed} | {moves_out} | {moves_in} | {hits} | {smaller} |"
        )


def _key(verdict: ThreatVerdict) -> set[str]:
    return set(verdict.moves) if verdict.verdict == "threat" else set()


def _is_older_rule(name: str) -> bool:
    """A variant that is the rules as they were: its sheet reads from the variant to the registry."""
    return name.startswith(("before", "without"))


def _asked_note(old: ThreatVerdict, new: ThreatVerdict) -> str:
    if old.complete == new.complete:
        return ""
    if new.complete:
        return " Asked now, not before (node cap)."
    capped = ", ".join(new.unconfirmed) or "the material search"
    return f" **No question after the change**: the node cap ended the search ({capped})."


def _line_note(line: GradedLine | None) -> str:
    if line is None:
        return "-"
    flags = [name for name, on in (("delay", line.delay), ("smaller", line.smaller)) if on]
    return line.kind + (f" ({', '.join(flags)})" if flags else "")


def _sheet_entry(number: int, item: Item, old: ThreatVerdict, new: ThreatVerdict) -> list[str]:
    board = chess.Board(item["fen"])
    null_board = null_move_board(board)
    side = "White" if board.turn == chess.WHITE else "Black"
    link = f"{_LICHESS}{null_board.fen().replace(' ', '_')}?color={side.lower()}"

    def names(moves: set[str]) -> str:
        return ", ".join(sorted(san_move(board, move) for move in moves)) or "-"

    after = {line.move: line for line in new.lines}
    rows = [
        f"### {number}. `{item['id']}`",
        "",
        f"{side} to move, ES {item['es_before']:.2f}. [If {side} passes]({link})",
        "",
        f"Verdict: {old.verdict} -> {new.verdict}. Key now: {names(_key(old))}. "
        f"Leaves: **{names(_key(old) - _key(new))}**. Joins: **{names(_key(new) - _key(old))}**. "
        f"Key after: {names(_key(new))}.{_asked_note(old, new)}",
        "",
        "| move | now | after | cost (ES) | forced material | line |",
        "|---|---|---|---|---|---|",
    ]
    for line in old.lines:
        cost = "-" if line.gain is None else f"{line.gain:.3f}"
        material = line.material if line.forced else "-"
        pv = calibrate.san_line(board, line.pv, _SHEET_LINE_PLIES)
        rows.append(
            f"| {san_move(board, line.move)} | {_line_note(line)} | {_line_note(after.get(line.move))} "
            f"| {cost} | {material} | {pv} |"
        )
    return [*rows, "", "Label: ", ""]


def print_sheet(name: str, questions: list[Item]) -> None:
    """Every recorded question whose key or verdict the variant changes, for the owner's labels."""
    rules = VARIANTS[name]
    entries: list[str] = []
    count = 0
    for item in questions:
        old, new = grade(item), grade(item, rules)
        if _is_older_rule(name):
            old, new = new, old
        same_key = old.verdict == new.verdict and _key(old) == _key(new)
        if same_key and old.complete == new.complete:
            continue
        count += 1
        entries += _sheet_entry(count, item, old, new)
    print(f'## Spot-check: every recorded key that "{name}" changes\n')
    print(
        f"{count} of {len(questions):,} questions. Label each: `ok` when the key after the change "
        "is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and "
        "a comment after `#`. A move that left the wins altogether shows `-` or its engine "
        'reading under "after".\n'
    )
    print("\n".join(entries))


def mirror_uci(uci: str) -> str:
    move = chess.Move.from_uci(uci)
    return chess.Move(
        chess.square_mirror(move.from_square), chess.square_mirror(move.to_square), move.promotion
    ).uci()


def mirror_item(item: Item) -> Item:
    """The question with colours swapped: the board turned top to bottom, every move with it, and
    the white-POV scores negated. The material search is left out: the mirror gets a fresh one."""
    return {
        "id": f"{item['id']}/mirror",
        "fen": chess.Board(item["fen"]).mirror().fen(),
        "es_before": item["es_before"],
        "lines": [
            {
                "pv": [mirror_uci(uci) for uci in line["pv"]],
                "cp": None if line["cp"] is None else -line["cp"],
                "mate": None if line["mate"] is None else -line["mate"],
            }
            for line in item["lines"]
        ],
    }


def _mirrored(moves: tuple[str, ...]) -> tuple[str, ...]:
    return tuple(mirror_uci(move) for move in moves)


def mirror_difference(verdict: ThreatVerdict, mirror: ThreatVerdict) -> str | None:
    """What differs between a verdict and the verdict of the mirrored question, None when the
    mirror got the mirrored answer: verdict, key and smaller threats in the same order, the kind of
    every line, completeness."""
    if verdict.verdict != mirror.verdict:
        return f"verdict {verdict.verdict} / {mirror.verdict}"
    if _mirrored(verdict.moves) != mirror.moves:
        return f"key {verdict.moves} / mirror {mirror.moves}"
    if _mirrored(verdict.smaller) != mirror.smaller:
        return f"smaller {verdict.smaller} / mirror {mirror.smaller}"
    if (verdict.complete, _mirrored(verdict.unconfirmed)) != (mirror.complete, mirror.unconfirmed):
        return f"complete {verdict.complete} / {mirror.complete}"
    kinds = [(mirror_uci(line.move), line.kind, line.delay, line.smaller) for line in verdict.lines]
    if kinds != [(line.move, line.kind, line.delay, line.smaller) for line in mirror.lines]:
        return "line kinds"
    return None


def _mirror_grade(job: tuple[Item, bool]) -> tuple[str, str | None, bool]:
    """(item id, the difference or None, whether both searches finished). Both material searches
    are run fresh, so the check does not lean on a recording."""
    item, symmetric_order = job
    rules = replace(DEFAULT_RULES, symmetric_order=symmetric_order)
    verdicts = [
        classify_threat(
            chess.Board(each["fen"]), each["es_before"], calibrate.engine_lines(each), rules
        )
        for each in (item, mirror_item(item))
    ]
    finished = verdicts[0].complete and verdicts[1].complete
    return item["id"], mirror_difference(*verdicts), finished


def report_mirror(items: list[Item], title: str, workers: int) -> None:
    for name, symmetric_order in (("registry", True), ("without G1", False)):
        with Pool(workers) as pool:
            done = pool.map(_mirror_grade, [(item, symmetric_order) for item in items], chunksize=4)
        differing = [(item_id, diff) for item_id, diff, _ in done if diff is not None]
        unfinished = sum(not finished for _, _, finished in done)
        print(
            f"{title}, {name}: {len(differing)} of {len(items)} differ with colours swapped "
            f"({unfinished} with a search the node cap ended)"
        )
        for item_id, diff in differing:
            print(f"    {item_id}: {diff}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--sheet", choices=sorted(VARIANTS), help="print one variant's sheet")
    parser.add_argument(
        "--material-before",
        type=Path,
        help="the material recording of the rules before round 5 (record_material.py --generation-order)",
    )
    parser.add_argument("--mirror", action="store_true", help="check colour symmetry (AC-4)")
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    args = parser.parse_args()
    calibrate._MATERIAL.update(calibrate.load_material(_DATA / "material_wins.json.gz"))
    if args.material_before:
        calibrate._MATERIAL_BEFORE.update(calibrate.load_material(args.material_before))
    seeds = calibrate.load(_DATA / "seed_lines.json.gz")
    anchors = calibrate.load(_DATA / "anchor_lines.json.gz")
    leadins = calibrate.load(_DATA / "leadin_lines.json.gz")
    if args.sheet:
        print_sheet(args.sheet, [item for item in seeds + anchors + leadins if is_asked(item)])
        return
    if args.mirror:
        asked_items = [item for item in seeds + anchors + leadins if is_asked(item)]
        report_mirror(asked_items, "Recorded questions", args.workers)
        fixture = json.loads(_FIXTURE.read_text())["entries"]
        report_mirror(fixture, "Fixture entries", args.workers)
        return
    by_id = {item["id"]: item for item in seeds + anchors + leadins if recorded(item)}
    text = _SHEET.read_text()

    report_keys("Second sheet, R5", r5_keys(text), by_id)
    named = {item_id: ("first", key) for item_id, key in NAMED_KEYS.items()}
    report_keys("First sheet, named keys", named, by_id)
    report_verdicts(first_sheet_labels(text), by_id)
    questions = [item for item in seeds + anchors + leadins if is_asked(item)]
    report_recordings(questions, [item for item in anchors if is_asked(item)])


if __name__ == "__main__":
    main()
