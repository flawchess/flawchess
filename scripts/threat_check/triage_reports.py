"""Triage the reports about a threat: what a later rule already fixed, and what is still open
(Phase 282, D-08, D-14; with Sparring since Phase 292, D-09).

Players report a Threat Check question from the solution screen, and a Sparring turn from the game
review (`disagree_reports`: reason, optional comment, the rules version of the key they saw). Of the
Sparring reports only those with a threat reason are read: this script cannot judge a guess or a move. This
script regrades every reported position with the real engine under the CURRENT rules and sorts the
reports:

- fixed: the reason is `not_a_threat` and a move of the key the trainer saw left the key; the
  reason is `answer_should_count` and the trainer's answer scores now (a smaller-threat arrow:
  is in the full key now); or, for any reason, the verdict changed. Only a window prepared under
  an OLDER rules version can be fixed: a regrade under the rules its key was made with differs
  only by engine noise, which no rule fixed.
- still open: the rest, written as a rule-candidates sheet in the format of
  `reports/threat-check/rule-candidates-*.md` (one entry per reported question, with every report
  on it: reason, comment, reported rules version, the trainer's answer), ready for labels.
- not regraded: the engine failed, or the position asks no question under the current rules.

A Sparring key is graded live, on a smaller budget, and the mode counts some threats as unclear. Two
things follow. A threat that was only counted as unclear (`engine_only`, `maia_cut`) is compared as the
threat the grader found. And a key whose search was cut off (`node_cap`) is never "fixed": the full
search here differs from it without any new rule.

Read-only on the database: every session opens with `default_transaction_read_only = on`. No user
id or name is read. Comments are the trainers' own words; read the sheet before committing it.

    dev:  localhost:5432 (flawchess-dev-db)
    prod: localhost:15432 (via bin/prod_db_tunnel.sh), run from the main checkout

Usage:
    uv run python scripts/threat_check/triage_reports.py --db dev
    uv run python scripts/threat_check/triage_reports.py --db prod --out temp/threat-check/triage.md
"""

from __future__ import annotations

import argparse
import asyncio
import datetime
import sys
from collections import Counter
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any, Literal

_REPO_ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_REPO_ROOT))

import chess  # noqa: E402
from sqlalchemy import select  # noqa: E402
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker  # noqa: E402

from app.core.config import db_url_for_target  # noqa: E402
from app.models.disagree_report import DisagreeReport  # noqa: E402
from app.models.sparring import SparringGame, SparringTurn  # noqa: E402
from app.models.threat_check import (  # noqa: E402
    AnswerKind,
    AnswerResult,
    QuestionVerdict,
    ThreatCheckAnswer,
    ThreatCheckQuestion,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.services.engine import EnginePool  # noqa: E402
from app.services.threat_check_grading import arrow_matches  # noqa: E402
from app.services.threat_check_rules import THREAT_RULES_VERSION  # noqa: E402
from app.services.threat_grader import ThreatVerdict, null_move_board  # noqa: E402
from app.services.threat_search import GradedQuestion, grade_question, pool_search  # noqa: E402
from scripts.blunder_check.sample import make_readonly_engine  # noqa: E402

Reason = Literal["not_a_threat", "threat_missed", "answer_should_count", "other"]
Status = Literal["fixed", "open", "not_regraded"]
# (question board with the player to move, the stored ES before the question) -> the regrade.
Regrader = Callable[[chess.Board, float], Awaitable[GradedQuestion | None]]

REASON_LABEL: dict[str, str] = {
    "not_a_threat": "Not a real threat",
    "threat_missed": "The solution missed a threat",
    "answer_should_count": "My answer should count",
    "other": "Other",
}
# The reasons of a Sparring report that are about the threat (D-09).
_SPARRING_REASONS: tuple[Reason, ...] = ("not_a_threat", "threat_missed", "answer_should_count")
_VERDICT_NAME: dict[int, str] = {
    int(QuestionVerdict.NONE): "none",
    int(QuestionVerdict.UNCLEAR): "unclear",
    int(QuestionVerdict.THREAT): "threat",
}
# `SparringTurn.unclear_reason`: a threat the mode does not ask for, and a search that was cut off.
_HIDDEN_THREATS = ("engine_only", "maia_cut")
_CAPPED = "node_cap"
_LICHESS = "https://lichess.org/analysis/standard/"
_SHEET_LINE_PLIES = 7
_SQUARES_LEN = 4
_DEFAULT_OUT_DIR = _REPO_ROOT / "reports" / "threat-check"


@dataclass(frozen=True)
class Report:
    """One trainer's report on a question, with what that trainer answered."""

    reason: Reason
    comment: str | None
    rules_version: int
    answer: AnswerKind | None
    arrow_uci: str | None
    result: AnswerResult | None


@dataclass
class ReportedQuestion:
    """One reported question (a window's question or a Sparring turn), with every report on it."""

    item_id: str
    fen: str
    es_before: float
    old_verdict: str
    old_key: tuple[str, ...]
    old_lines: list[dict[str, Any]]
    # The rules the key was made under.
    rules_version: int
    reports: list[Report] = field(default_factory=list)
    # Sparring: why a threat counted as unclear, or why its search is incomplete.
    unclear_reason: str | None = None


@dataclass(frozen=True)
class Triaged:
    question: ReportedQuestion
    regraded: ThreatVerdict | None
    # One status per report of the question, in order.
    statuses: tuple[Status, ...]


# ---------------------------------------------------------------------------
# Reading (read-only)
# ---------------------------------------------------------------------------


def _question_fen(window: ThreatCheckWindow, question: ThreatCheckQuestion) -> str:
    board = chess.Board(window.start_fen)
    for uci in window.move_ucis.split()[: question.ply - window.first_ply]:
        board.push_uci(uci)
    return board.fen()


async def _reported_windows(session: AsyncSession) -> list[ReportedQuestion]:
    """Every reported Threat Check question with its stored key and the reports on it, oldest first."""
    stmt = (
        select(DisagreeReport, ThreatCheckWindow, ThreatCheckQuestion, ThreatCheckAnswer)
        .join(
            ThreatCheckSessionWindow,
            ThreatCheckSessionWindow.id == DisagreeReport.session_window_id,
        )
        .join(ThreatCheckWindow, ThreatCheckWindow.id == ThreatCheckSessionWindow.window_id)
        .join(
            ThreatCheckQuestion,
            (ThreatCheckQuestion.window_id == ThreatCheckWindow.id)
            & (ThreatCheckQuestion.idx == DisagreeReport.question_idx),
        )
        .outerjoin(
            ThreatCheckAnswer,
            (ThreatCheckAnswer.session_window_id == DisagreeReport.session_window_id)
            & (ThreatCheckAnswer.question_idx == DisagreeReport.question_idx),
        )
        .order_by(DisagreeReport.created_at, DisagreeReport.id)
    )
    by_question: dict[tuple[int, int], ReportedQuestion] = {}
    for report, window, question, answer in (await session.execute(stmt)).all():
        key = (window.id, question.idx)
        item = by_question.get(key)
        if item is None:
            item = ReportedQuestion(
                item_id=f"report-w{window.id}-q{question.idx}",
                fen=_question_fen(window, question),
                es_before=float(question.es_before),
                old_verdict=_VERDICT_NAME[question.verdict],
                old_key=tuple(question.key_ucis.split()),
                old_lines=list(question.lines),
                rules_version=window.rules_version,
            )
            by_question[key] = item
        has_answer = answer is not None and answer.result is not None
        item.reports.append(
            Report(
                reason=report.reason,
                comment=report.comment,
                rules_version=report.rules_version,
                answer=AnswerKind(answer.answer)
                if has_answer and answer.answer is not None
                else None,
                arrow_uci=answer.arrow_uci if has_answer else None,
                result=AnswerResult(answer.result) if has_answer else None,
            )
        )
    return list(by_question.values())


def _sparring_question(game: SparringGame, turn: SparringTurn) -> ReportedQuestion | None:
    """The turn as a question; None without a threat grade."""
    if turn.verdict is None or turn.es is None or turn.threat_rules_version is None:
        return None
    board = chess.Board()
    for uci in game.moves.split()[: turn.ply]:
        board.push_uci(uci)
    hidden = turn.unclear_reason in _HIDDEN_THREATS
    return ReportedQuestion(
        item_id=f"report-s{turn.id}",
        fen=board.fen(),
        es_before=turn.es,
        old_verdict="threat" if hidden else _VERDICT_NAME[turn.verdict],
        old_key=tuple(turn.key_ucis.split()),
        # A turn keeps no lines, only its key.
        old_lines=[],
        rules_version=turn.threat_rules_version,
        unclear_reason=turn.unclear_reason,
    )


async def _reported_turns(session: AsyncSession) -> list[ReportedQuestion]:
    """Every Sparring turn reported for its threat, oldest first. A turn has one report at most."""
    stmt = (
        select(DisagreeReport, SparringGame, SparringTurn)
        .join(SparringTurn, SparringTurn.id == DisagreeReport.sparring_turn_id)
        .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
        .where(DisagreeReport.reason.in_(_SPARRING_REASONS))
        .order_by(DisagreeReport.created_at, DisagreeReport.id)
    )
    questions: list[ReportedQuestion] = []
    for report, game, turn in (await session.execute(stmt)).all():
        question = _sparring_question(game, turn)
        if question is None:
            continue
        question.reports.append(
            Report(
                reason=report.reason,
                comment=report.comment,
                rules_version=question.rules_version,
                answer=None if turn.answer is None else AnswerKind(turn.answer),
                arrow_uci=turn.arrow_uci,
                result=None if turn.threat_result is None else AnswerResult(turn.threat_result),
            )
        )
        questions.append(question)
    return questions


async def load_reported(session: AsyncSession) -> list[ReportedQuestion]:
    return [*await _reported_windows(session), *await _reported_turns(session)]


# ---------------------------------------------------------------------------
# Sorting (pure)
# ---------------------------------------------------------------------------


def _new_key(verdict: ThreatVerdict) -> tuple[str, ...]:
    return verdict.moves if verdict.verdict == "threat" else ()


def _old_threat_key(question: ReportedQuestion) -> tuple[str, ...]:
    return question.old_key if question.old_verdict == "threat" else ()


def _answer_scores_now(report: Report, verdict: ThreatVerdict) -> bool:
    """Whether the trainer's answer earns points under the regraded key (D-12, D-16, D-70)."""
    if report.answer == AnswerKind.NO_THREAT:
        return verdict.verdict in ("none", "unclear")
    if report.answer != AnswerKind.ARROW or report.arrow_uci is None:
        return False
    # An unclear question accepts its costly arrows; a threat question its key and, for one
    # point, its smaller threats.
    accepted = [*verdict.moves, *verdict.smaller]
    return arrow_matches(report.arrow_uci, accepted)


def _scored_before(report: Report) -> bool:
    return report.result in (
        AnswerResult.CAUGHT,
        AnswerResult.CORRECT_NONE,
        AnswerResult.ACCEPTED_UNCLEAR,
        AnswerResult.SMALLER_THREAT,
    )


def _scores_more_now(report: Report, verdict: ThreatVerdict) -> bool:
    """Whether an `answer_should_count` report's answer earns more under the regraded key.

    Review fix (Phase 282): a smaller-threat arrow scored one point, so it counted as "scored
    before" and its report read open even when the arrow had joined the full key."""
    if report.result == AnswerResult.SMALLER_THREAT:
        return report.arrow_uci is not None and arrow_matches(report.arrow_uci, list(verdict.moves))
    return _answer_scores_now(report, verdict) and not _scored_before(report)


def report_status(question: ReportedQuestion, report: Report, verdict: ThreatVerdict) -> Status:
    """D-14: fixed when the verdict changed, when a `not_a_threat` report's key lost a move, or
    when an `answer_should_count` report's answer scores more now than it did.

    Review fix (Phase 282): a window prepared under the current rules was regraded under the
    same rules, and engine noise between the two searches read as "fixed by a later rule"."""
    if question.rules_version >= THREAT_RULES_VERSION or question.unclear_reason == _CAPPED:
        return "open"
    if verdict.verdict != question.old_verdict:
        return "fixed"
    if report.reason == "not_a_threat":
        left = set(_old_threat_key(question)) - set(_new_key(verdict))
        return "fixed" if left else "open"
    if report.reason == "answer_should_count":
        return "fixed" if _scores_more_now(report, verdict) else "open"
    return "open"


async def triage(questions: Sequence[ReportedQuestion], regrade: Regrader) -> list[Triaged]:
    """Regrade every reported question once and sort its reports."""
    out: list[Triaged] = []
    for question in questions:
        graded = await regrade(chess.Board(question.fen), question.es_before)
        if graded is None:
            statuses: tuple[Status, ...] = ("not_regraded",) * len(question.reports)
            out.append(Triaged(question, None, statuses))
            continue
        out.append(
            Triaged(
                question,
                graded.verdict,
                tuple(report_status(question, r, graded.verdict) for r in question.reports),
            )
        )
    return out


# ---------------------------------------------------------------------------
# Rendering (the rule-candidates sheet format)
# ---------------------------------------------------------------------------


def _san(board: chess.Board, uci: str) -> str:
    """SAN of the opponent's move `uci` after the player passes."""
    null_board = null_move_board(board)
    try:
        return null_board.san(chess.Move.from_uci(uci))
    except ValueError, AssertionError:
        return uci


def _san_line(board: chess.Board, pv: Sequence[str]) -> str:
    walk = null_move_board(board)
    out: list[str] = []
    for uci in list(pv)[:_SHEET_LINE_PLIES]:
        try:
            move = chess.Move.from_uci(uci)
        except ValueError:
            break
        if move not in walk.legal_moves:
            break
        out.append(walk.san(move))
        walk.push(move)
    return " ".join(out)


def _names(board: chess.Board, moves: Sequence[str]) -> str:
    return ", ".join(sorted(_san(board, move) for move in moves)) or "-"


def _old_note(line: dict[str, Any]) -> str:
    flags = [name for name in ("delay", "smaller") if line.get(name)]
    return str(line["kind"]) + (f" ({', '.join(flags)})" if flags else "")


def _new_lines(verdict: ThreatVerdict | None) -> list[dict[str, Any]]:
    """The regraded lines in the stored shape, for a Sparring turn, which keeps none."""
    return [] if verdict is None else [asdict(line) for line in verdict.lines]


def _new_notes(verdict: ThreatVerdict | None) -> dict[str, str]:
    if verdict is None:
        return {}
    notes: dict[str, str] = {}
    for line in verdict.lines:
        flags = [name for name, on in (("delay", line.delay), ("smaller", line.smaller)) if on]
        notes[line.move] = line.kind + (f" ({', '.join(flags)})" if flags else "")
    return notes


def _answer_text(board: chess.Board, report: Report) -> str:
    if report.answer == AnswerKind.ARROW and report.arrow_uci is not None:
        full = next(
            (
                m.uci()
                for m in null_move_board(board).legal_moves
                if m.uci()[:_SQUARES_LEN] == report.arrow_uci[:_SQUARES_LEN]
            ),
            report.arrow_uci,
        )
        answer = f"arrow {_san(board, full)}"
    elif report.answer == AnswerKind.NO_THREAT:
        answer = "No threat"
    elif report.answer == AnswerKind.TIMEOUT:
        answer = "timeout"
    else:
        answer = "-"
    result = "-" if report.result is None else report.result.name.lower()
    return f"{answer} ({result})"


def _report_lines(board: chess.Board, item: Triaged) -> list[str]:
    rows = [
        "| reason | status | rules version | trainer's answer | comment |",
        "|---|---|---|---|---|",
    ]
    for report, status in zip(item.question.reports, item.statuses, strict=True):
        comment = (report.comment or "-").replace("|", "\\|").replace("\n", " ")
        rows.append(
            f"| {REASON_LABEL[report.reason]} | {status} | {report.rules_version} "
            f"| {_answer_text(board, report)} | {comment} |"
        )
    return rows


def sheet_entry(number: int, item: Triaged) -> list[str]:
    question = item.question
    board = chess.Board(question.fen)
    null_board = null_move_board(board)
    side = "White" if board.turn == chess.WHITE else "Black"
    link = f"{_LICHESS}{null_board.fen().replace(' ', '_')}?color={side.lower()}"
    old_key = _old_threat_key(question)
    new = item.regraded
    new_key = () if new is None else _new_key(new)
    new_verdict = "not regraded" if new is None else new.verdict
    after = _new_notes(new)
    rows = [
        f"### {number}. `{question.item_id}`",
        "",
        f"{side} to move, ES {question.es_before:.2f}. [If {side} passes]({link})",
        "",
        *(
            [f"Sparring counted it as unclear: `{question.unclear_reason}`.", ""]
            if question.unclear_reason is not None
            else []
        ),
        f"Verdict: {question.old_verdict} -> {new_verdict}. Key shown: {_names(board, old_key)}. "
        f"Leaves: **{_names(board, sorted(set(old_key) - set(new_key)))}**. "
        f"Joins: **{_names(board, sorted(set(new_key) - set(old_key)))}**. "
        f"Key now: {_names(board, new_key)}.",
        "",
        *_report_lines(board, item),
        "",
        "| move | shown | now | cost (ES) | forced material | line |",
        "|---|---|---|---|---|---|",
    ]
    for line in question.old_lines or _new_lines(new):
        gain = line.get("gain")
        cost = "-" if gain is None else f"{float(gain):.3f}"
        material = line.get("material") if line.get("forced") else "-"
        move = str(line["move"])
        rows.append(
            f"| {_san(board, move)} | {_old_note(line) if question.old_lines else '-'} | {after.get(move, '-')} | {cost} "
            f"| {material} | {_san_line(board, line.get('pv') or [move])} |"
        )
    return [*rows, "", "Label: ", ""]


def render(items: Sequence[Triaged], *, db: str, today: datetime.date) -> str:
    """The triage report: counts per reason, the fixed reports, and the open sheet."""
    per_reason: Counter[tuple[str, Status]] = Counter()
    for item in items:
        for report, status in zip(item.question.reports, item.statuses, strict=True):
            per_reason[(report.reason, status)] += 1
    total = sum(per_reason.values())
    out = [
        f"# Reports about a threat, triage ({today.isoformat()}, {db})",
        "",
        f"{total} reports on {len(items)} questions, regraded under rules version "
        f"{THREAT_RULES_VERSION} by `scripts/threat_check/triage_reports.py`. Comments are the "
        "trainers' own words: read them before committing this file.",
        "",
        "| reason | reports | fixed | still open | not regraded |",
        "|---|---|---|---|---|",
    ]
    for reason, label in REASON_LABEL.items():
        fixed = per_reason[(reason, "fixed")]
        still = per_reason[(reason, "open")]
        skipped = per_reason[(reason, "not_regraded")]
        out.append(f"| {label} | {fixed + still + skipped} | {fixed} | {still} | {skipped} |")
    fixed_items = [item for item in items if set(item.statuses) == {"fixed"}]
    open_items = [item for item in items if "open" in item.statuses]
    skipped_items = [item for item in items if set(item.statuses) == {"not_regraded"}]
    out += ["", f"## Fixed by a later rule ({len(fixed_items)} questions)", ""]
    for item in fixed_items:
        question = item.question
        board = chess.Board(question.fen)
        assert item.regraded is not None  # a fixed report has a regrade
        reasons = ", ".join(sorted({REASON_LABEL[r.reason] for r in question.reports}))
        out.append(
            f"- `{question.item_id}` ({reasons}): {question.old_verdict} "
            f"[{_names(board, _old_threat_key(question))}] -> {item.regraded.verdict} "
            f"[{_names(board, _new_key(item.regraded))}]"
        )
    if not fixed_items:
        out.append("None.")
    out += ["", f"## Not regraded ({len(skipped_items)} questions)", ""]
    out += [
        f"- `{item.question.item_id}`: the engine failed or the position asks no question now"
        for item in skipped_items
    ] or ["None."]
    out += [
        "",
        f"## Still open: rule candidates ({len(open_items)} questions)",
        "",
        "Label each: `ok` when the key now is right, `keep <move>` / `drop <move>` for a move "
        "that should be in or out of the key, and a comment after `#`.",
        "",
    ]
    for number, item in enumerate(open_items, start=1):
        out += sheet_entry(number, item)
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------


async def _run(db: str, out_path: Path) -> None:
    engine = make_readonly_engine(db_url_for_target(db))
    try:
        async with async_sessionmaker(engine, expire_on_commit=False)() as session:
            questions = await load_reported(session)
    finally:
        await engine.dispose()
    print(f"{sum(len(q.reports) for q in questions)} reports on {len(questions)} questions")
    pool = EnginePool(size=1)
    await pool.start()
    try:
        search = pool_search(pool)

        async def regrade(board: chess.Board, es_before: float) -> GradedQuestion | None:
            return await grade_question(board, es_before, search)

        items = await triage(questions, regrade)
    finally:
        await pool.stop()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(render(items, db=db, today=datetime.date.today()))
    counts = Counter(status for item in items for status in item.statuses)
    print(
        f"fixed {counts['fixed']}, still open {counts['open']}, "
        f"not regraded {counts['not_regraded']} -> {out_path}"
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--db", choices=["dev", "prod"], required=True)
    parser.add_argument("--out", type=Path, help="output file (default: reports/threat-check/)")
    args = parser.parse_args()
    default = _DEFAULT_OUT_DIR / f"rule-candidates-{datetime.date.today().isoformat()}-reports.md"
    asyncio.run(_run(args.db, args.out or default))


if __name__ == "__main__":
    main()
