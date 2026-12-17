"""What two thoughtless strategies score in Threat Check (Phase 282 AC-12).

The Score % board ranks by the share of the points on offer. It is only worth publishing if a
trainer who does not look at the board cannot reach a respectable figure. Two such strategies:

- "always No threat": press the button on every question;
- "always the most valuable capture": draw the opponent's capture of the most valuable piece
  (ties: the least valuable attacker, then the move's UCI), and press No threat when the opponent
  has no capture.

Two readings, both without an engine and with the app's own `grade_answer`:

1. The recorded questions (`reports/threat-check/data`, graded under the registry): every asked
   question on its own, as the share answered right and the share of its points earned.
2. Stored windows of a database (`--db dev` after `fill_pool.py`): each window played as the
   drill plays it. The first wrong answer ends the window, and the points on offer count every
   question of the window, reached or not, so this is the figure the board would show.
   After the last question, whatever the answer there, the app asks for a good move for one more
   point (D-33). Neither strategy has a rule for it, so each gets both bounds: the point never
   earned and always earned where the last question was reached.

An arrow outside a question's stored lines gets a search of its own in the app (D-48), and a
"near" line is then accepted on a question without a threat. With `--engine` the script runs
that search too (the app's `search_arrow_line`, a local engine), so the capture strategy is
graded exactly as the app would. Without it the strategy is given twice: strict (such an arrow
is wrong) and generous (every such arrow is accepted); the true figure lies between the two.

Usage:
    uv run python scripts/threat_check/score_gaming.py
    uv run python scripts/threat_check/score_gaming.py --db dev --engine
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final, Literal

import chess
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine

_REPO_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_REPO_ROOT))

from app.core.config import db_url_for_target  # noqa: E402
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.threat_check import (  # noqa: E402
    CORRECT_RESULTS,
    AnswerKind,
    QuestionVerdict,
    ThreatCheckQuestion,
    ThreatCheckWindow,
)
from app.models.user import User  # noqa: E402, F401
from app.services.threat_check_grading import LineKind, grade_answer, question_points  # noqa: E402
from app.services.threat_check_rules import BETTER_MOVE_POINTS, THREAT_RULES_VERSION  # noqa: E402
from app.services import engine as engine_service  # noqa: E402
from app.services.threat_grader import null_move_board  # noqa: E402
from app.services.threat_search import search_arrow_line  # noqa: E402
from scripts.threat_check import calibrate  # noqa: E402

_DATA: Final = _REPO_ROOT / "reports" / "threat-check" / "data"
_RECORDINGS: Final = ("seed_lines.json.gz", "anchor_lines.json.gz", "leadin_lines.json.gz")
_VERDICT: Final = {
    "none": QuestionVerdict.NONE,
    "unclear": QuestionVerdict.UNCLEAR,
    "threat": QuestionVerdict.THREAT,
}
# Piece values for "most valuable": the usual 1, 3, 3, 5, 9; the king is never captured.
_VALUE: Final = {
    chess.PAWN: 1,
    chess.KNIGHT: 3,
    chess.BISHOP: 3,
    chess.ROOK: 5,
    chess.QUEEN: 9,
    chess.KING: 0,
}
# The attacker's rank for the tie-break "least valuable attacker". Review fix (Phase 282): the
# king ranked as the cheapest attacker (value 0), so a king capture won every tie; as an attacker
# it is the most valuable piece.
_ATTACKER_VALUE: Final = {**_VALUE, chess.KING: 100}
PERCENT: Final[int] = 100


@dataclass(frozen=True)
class Question:
    """One question as the grader stored it, on the board the player sees."""

    board: chess.Board
    verdict: QuestionVerdict
    key_ucis: tuple[str, ...]
    smaller_ucis: tuple[str, ...]
    # First moves of the stored lines: an arrow among them is graded from the key alone.
    line_ucis: tuple[str, ...]
    es_before: float


@dataclass(frozen=True)
class Answer:
    kind: AnswerKind
    arrow_uci: str | None = None


Strategy = Callable[[Question], Answer]
NO_THREAT: Final = Answer(AnswerKind.NO_THREAT)


def always_no_threat(_question: Question) -> Answer:
    return NO_THREAT


def top_capture(board: chess.Board) -> str | None:
    """The opponent's capture of the most valuable piece once the player passes, as UCI."""
    passed = null_move_board(board)
    best: tuple[int, int, str] | None = None
    for move in passed.legal_moves:
        # Review fix (Phase 282): a capture that promotes appeared four times, and the UCI
        # tie-break chose the bishop. An arrow is squares only; the app reads it as the queen.
        if not passed.is_capture(move) or move.promotion not in (None, chess.QUEEN):
            continue
        victim = passed.piece_type_at(move.to_square) or chess.PAWN  # en passant: a pawn
        attacker = passed.piece_type_at(move.from_square) or chess.PAWN
        rank = (-_VALUE[victim], _ATTACKER_VALUE[attacker], move.uci())
        if best is None or rank < best:
            best = rank
    return None if best is None else best[2]


def always_top_capture(question: Question) -> Answer:
    arrow = top_capture(question.board)
    return NO_THREAT if arrow is None else Answer(AnswerKind.ARROW, arrow)


# How an arrow outside the stored lines is read: never accepted, always accepted as a near
# threat, or by the app's own search (the kinds found by `resolve_arrow_lines`).
Reading = Literal["strict", "generous", "searched"]
_SQUARES_LEN: Final = 4
# Searched line kinds by (board FEN, arrow): filled by `resolve_arrow_lines`.
_SEARCHED: dict[tuple[str, str], LineKind | None] = {}
_SEARCH_CONCURRENCY: Final = 4


def _outside_lines(question: Question, arrow_uci: str) -> bool:
    return arrow_uci[:_SQUARES_LEN] not in {uci[:_SQUARES_LEN] for uci in question.line_ucis}


def _line_kind(question: Question, answer: Answer, reading: Reading) -> LineKind | None:
    arrow = answer.arrow_uci
    if answer.kind != AnswerKind.ARROW or arrow is None or not _outside_lines(question, arrow):
        return None
    if reading == "searched":
        return _SEARCHED.get((question.board.fen(), arrow))
    if reading == "generous" and question.verdict != QuestionVerdict.THREAT:
        return "near"
    return None


@dataclass(frozen=True)
class Searches:
    """The arrow searches `resolve_arrow_lines` ran, and how many found no line.

    Review fix (Phase 282): a search that found no line reads as a wrong arrow, as in the app,
    but was not counted, so a dead engine looked like a strict reading."""

    run: int
    failed: int


async def resolve_arrow_lines(questions: Sequence[Question], strategy: Strategy) -> Searches:
    """Search every arrow of the strategy that lies outside its question's stored lines, as the
    app does at answer time."""
    await engine_service.start_engine()
    gate = asyncio.Semaphore(_SEARCH_CONCURRENCY)
    jobs: dict[tuple[str, str], Question] = {}
    for question in questions:
        arrow = strategy(question).arrow_uci
        if arrow is not None and _outside_lines(question, arrow):
            jobs.setdefault((question.board.fen(), arrow), question)

    async def _search(key: tuple[str, str], question: Question) -> None:
        async with gate:
            line = await search_arrow_line(question.board, question.es_before, key[1])
        _SEARCHED[key] = None if line is None else line.kind

    try:
        await asyncio.gather(*(_search(key, question) for key, question in jobs.items()))
    finally:
        await engine_service.stop_engine()
    return Searches(run=len(jobs), failed=sum(1 for key in jobs if _SEARCHED.get(key) is None))


def points_for(question: Question, answer: Answer, *, reading: Reading) -> tuple[int, bool]:
    """(points, the window goes on) for the answer, by the app's grader."""
    line_kind = _line_kind(question, answer, reading)
    grade = grade_answer(
        verdict=question.verdict,
        key_ucis=question.key_ucis,
        kind=answer.kind,
        arrow_uci=answer.arrow_uci,
        late=False,
        arrow_line_kind=line_kind,
        smaller_ucis=question.smaller_ucis,
    )
    return grade.points, grade.result in CORRECT_RESULTS


@dataclass
class Tally:
    questions: int = 0
    right: int = 0
    scored: int = 0
    possible: int = 0
    # D-33: windows whose last question was reached, so a good move could still be played.
    better_moves: int = 0

    def row(self, label: str) -> str:
        right = PERCENT * self.right / self.questions if self.questions else 0.0
        score = PERCENT * self.scored / self.possible if self.possible else 0.0
        return f"| {label} | {self.right:,} of {self.questions:,} ({right:.1f}%) | {self.scored:,} of {self.possible:,} | {score:.1f}% |"

    def window_row(self, label: str) -> str:
        """The row of a played-windows table: both bounds of the better-move point (D-33)."""
        right = PERCENT * self.right / self.questions if self.questions else 0.0
        cells = []
        for scored in (self.scored, self.scored + self.better_moves * BETTER_MOVE_POINTS):
            score = PERCENT * scored / self.possible if self.possible else 0.0
            cells.append(f"{scored:,} of {self.possible:,} ({score:.1f}%)")
        answers = f"{self.right:,} of {self.questions:,} ({right:.1f}%)"
        return f"| {label} | {answers} | {self.better_moves:,} | {cells[0]} | {cells[1]} |"


def play_questions(questions: Sequence[Question], strategy: Strategy, *, reading: Reading) -> Tally:
    """Every question on its own."""
    tally = Tally()
    for question in questions:
        points, right = points_for(question, strategy(question), reading=reading)
        tally.questions += 1
        tally.right += right
        tally.scored += points
        tally.possible += question_points(question.verdict)
    return tally


def play_windows(
    windows: Sequence[Sequence[Question]], strategy: Strategy, *, reading: Reading
) -> Tally:
    """Each window as the drill plays it: the first wrong answer ends it, and its points on
    offer count every question, reached or not, and the better move after the last one (D-33),
    which is played whatever the answer there was."""
    tally = Tally()
    for window in windows:
        tally.possible += sum(question_points(q.verdict) for q in window) + BETTER_MOVE_POINTS
        for position, question in enumerate(window, start=1):
            points, right = points_for(question, strategy(question), reading=reading)
            tally.questions += 1
            tally.right += right
            tally.scored += points
            tally.better_moves += position == len(window)
            if not right:
                break
    return tally


# The scale the two strategies are read against: a trainer who answers every question right
# with the same probability, independently.
REFERENCE_ACCURACIES: Final[tuple[float, ...]] = (0.5, 0.6, 0.7, 0.8, 0.9)


def score_for_accuracy(
    windows: Sequence[Sequence[Question]], accuracy: float, *, better_move: bool
) -> float:
    """The expected Score % of a trainer who is right on each question with probability
    `accuracy`: question i of a window is reached and answered right with accuracy ** (i + 1).
    `better_move`: the point after the last question (D-33) is earned whenever that question is
    reached, else never."""
    scored = possible = 0.0
    for window in windows:
        reach = 1.0
        possible += BETTER_MOVE_POINTS
        if better_move:
            scored += BETTER_MOVE_POINTS * accuracy ** (len(window) - 1)
        for question in window:
            reach *= accuracy
            points = question_points(question.verdict)
            scored += reach * points
            possible += points
    return PERCENT * scored / possible if possible else 0.0


_CAPTURE: Final = "Always the most valuable capture"


def strategies(*, searched: bool) -> tuple[tuple[str, Strategy, Reading], ...]:
    """The rows of a table: with the engine the capture strategy has one exact row."""
    if searched:
        capture: tuple[tuple[str, Strategy, Reading], ...] = (
            (_CAPTURE, always_top_capture, "searched"),
        )
    else:
        capture = (
            (f"{_CAPTURE}, strict", always_top_capture, "strict"),
            (f"{_CAPTURE}, generous", always_top_capture, "generous"),
        )
    return (("Always No threat", always_no_threat, "strict"), *capture)


_HEADER: Final = "| Strategy | Answers right | Points | Score % |\n|---|---|---|---|"
_WINDOW_HEADER: Final = (
    "| Strategy | Answers right | Last question reached | Better move never earned "
    "| Better move always earned |\n|---|---|---|---|---|"
)


def recorded_questions() -> list[Question]:
    """The asked questions of the committed recordings, graded under the registry."""
    calibrate._MATERIAL.update(calibrate.load_material(_DATA / "material_wins.json.gz"))
    calibrate._SCORES.update(calibrate.load_scores(_DATA / "move_scores.json.gz"))
    items = [item for name in _RECORDINGS for item in calibrate.load(_DATA / name)]
    questions: list[Question] = []
    for item in items:
        if not calibrate.is_asked(item):
            continue
        verdict = calibrate.grade(item)
        # G2: a verdict that is not complete asks no question in the drill.
        if not verdict.complete:
            continue
        questions.append(
            Question(
                board=chess.Board(item["fen"]),
                verdict=_VERDICT[verdict.verdict],
                key_ucis=tuple(verdict.moves),
                smaller_ucis=tuple(verdict.smaller),
                line_ucis=tuple(line.move for line in verdict.lines),
                es_before=float(item["es_before"]),
            )
        )
    return questions


async def stored_windows(db: Literal["dev", "prod"]) -> list[list[Question]]:
    """The anchored windows of the current rules, with each question on its board."""
    engine = create_async_engine(
        db_url_for_target(db),
        pool_size=1,
        max_overflow=0,
        connect_args={"server_settings": {"default_transaction_read_only": "on"}},
    )
    try:
        async with engine.connect() as conn:
            window_rows = (
                await conn.execute(
                    select(
                        ThreatCheckWindow.id,
                        ThreatCheckWindow.start_fen,
                        ThreatCheckWindow.move_ucis,
                        ThreatCheckWindow.first_ply,
                    ).where(
                        ThreatCheckWindow.rules_version == THREAT_RULES_VERSION,
                        ThreatCheckWindow.kind == "anchored",
                        # D-33: a window without a best move is never served.
                        ThreatCheckWindow.best_move_uci.is_not(None),
                    )
                )
            ).all()
            question_rows = (
                await conn.execute(
                    select(
                        ThreatCheckQuestion.window_id,
                        ThreatCheckQuestion.ply,
                        ThreatCheckQuestion.verdict,
                        ThreatCheckQuestion.key_ucis,
                        ThreatCheckQuestion.lines,
                        ThreatCheckQuestion.es_before,
                    )
                    .where(ThreatCheckQuestion.window_id.in_([row[0] for row in window_rows]))
                    .order_by(ThreatCheckQuestion.window_id, ThreatCheckQuestion.idx)
                )
            ).all()
    finally:
        await engine.dispose()
    by_window: dict[int, list[tuple[int, int, str, list[dict[str, object]], float]]] = {}
    for window_id, ply, verdict, key_ucis, lines, es_before in question_rows:
        by_window.setdefault(window_id, []).append(
            (ply, verdict, key_ucis, lines or [], float(es_before))
        )
    windows: list[list[Question]] = []
    for window_id, start_fen, move_ucis, first_ply in window_rows:
        moves = move_ucis.split(" ") if move_ucis else []
        window: list[Question] = []
        for ply, verdict, key_ucis, lines, es_before in by_window.get(window_id, []):
            board = chess.Board(start_fen)
            for uci in moves[: ply - first_ply]:
                board.push_uci(uci)
            window.append(
                Question(
                    board=board,
                    verdict=QuestionVerdict(verdict),
                    key_ucis=tuple(key_ucis.split(" ")) if key_ucis else (),
                    smaller_ucis=tuple(str(line["move"]) for line in lines if line.get("smaller")),
                    line_ucis=tuple(str(line["move"]) for line in lines),
                    es_before=es_before,
                )
            )
        if window:
            windows.append(window)
    return windows


def _mix(questions: Sequence[Question]) -> str:
    counts = {verdict: sum(q.verdict == verdict for q in questions) for verdict in QuestionVerdict}
    return (
        f"{counts[QuestionVerdict.THREAT]:,} threat, {counts[QuestionVerdict.UNCLEAR]:,} unclear, "
        f"{counts[QuestionVerdict.NONE]:,} none"
    )


def render(
    recorded: Sequence[Question],
    windows: Sequence[Sequence[Question]] | None,
    *,
    searches: Searches | None,
) -> str:
    rows = strategies(searched=searches is not None)
    how = (
        "no engine: an arrow outside a question's stored lines is read strictly and generously"
        if searches is None
        else "arrows outside a question's stored lines searched as the app does "
        f"({searches.run:,} searches, {searches.failed:,} without a line, read as wrong as in "
        "the app)"
    )
    lines = [
        "# Threat Check: what thoughtless strategies score (AC-12)",
        "",
        f"Rules version {THREAT_RULES_VERSION}. Graded with the app's `grade_answer`; {how}.",
        "",
        f"## Recorded questions, each on its own ({len(recorded):,}: {_mix(recorded)})",
        "",
        _HEADER,
    ]
    for label, strategy, reading in rows:
        lines.append(play_questions(recorded, strategy, reading=reading).row(label))
    if windows is not None:
        flat = [q for window in windows for q in window]
        lines += [
            "",
            f"## Stored windows, played as the drill plays them ({len(windows):,} windows, "
            f"{len(flat):,} questions: {_mix(flat)})",
            "",
            "The first wrong answer ends a window; its points on offer count every question and "
            "the better move after the last one (D-33). This is the Score % the board would show. "
            "The strategies have no rule for the better move, so both bounds are given: the point "
            "never earned, and always earned where the last question was reached.",
            "",
            _WINDOW_HEADER,
        ]
        for label, strategy, reading in rows:
            lines.append(play_windows(windows, strategy, reading=reading).window_row(label))
        lines += [
            "",
            "For scale, a trainer who answers each question right with the same probability:",
            "",
            "| Questions answered right | Better move never earned | Better move always earned |",
            "|---|---|---|",
        ]
        for accuracy in REFERENCE_ACCURACIES:
            never, always = (
                score_for_accuracy(windows, accuracy, better_move=earned)
                for earned in (False, True)
            )
            lines.append(f"| {accuracy:.0%} | {never:.1f}% | {always:.1f}% |")
    return "\n".join(lines) + "\n"


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--db", choices=["dev", "prod"], help="also play this database's windows")
    parser.add_argument("--out", type=Path, help="write the report here instead of stdout")
    parser.add_argument(
        "--engine",
        action="store_true",
        help="search arrows outside the stored lines, as the app does",
    )
    args = parser.parse_args(argv)
    windows = asyncio.run(stored_windows(args.db)) if args.db else None
    recorded = recorded_questions()
    searches: Searches | None = None
    if args.engine:
        every = [*recorded, *(q for window in windows or [] for q in window)]
        searches = asyncio.run(resolve_arrow_lines(every, always_top_capture))
    report = render(recorded, windows, searches=searches)
    if args.out is None:
        print(report, end="")
    else:
        args.out.write_text(report)
        print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
