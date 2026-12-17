"""Triage of Threat Check reports (Phase 282 D-14, AC-3).

Reports are made through the API on seeded windows; the triage script's reader runs on the test
database and its regrade is a stub that hands out a chosen key per question, so no engine runs.
"""

from __future__ import annotations

import datetime
from typing import Any

import chess
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.threat_check import AnswerKind, AnswerResult
from app.services import threat_check_service
from app.services.threat_check_rules import THREAT_RULES_VERSION
from app.services.threat_grader import ThreatVerdict
from app.services.threat_search import GradedQuestion
from scripts.threat_check import triage_reports as triage
from tests.threat_check_api import (
    BASE,
    Q_NONE,
    Clock,
    Ctx,
    anim,
    answer,
    api_client,
    begin,
    open_session,
    waste_better_move,
)
from tests.threat_check_seed import SeedQuestion, board_before, null_moves

pytestmark = pytest.mark.usefixtures("scheduled")

_TWO_KEY = SeedQuestion("threat", key_count=2)
_TODAY = datetime.date(2026, 12, 11)


async def _no_own_line(board: chess.Board, es_before: float, arrow_uci: str) -> None:
    return None


class _Regrade:
    """The stub grader: per question FEN the verdict under "the current rules", else a failure."""

    def __init__(self, verdicts: dict[str, ThreatVerdict]) -> None:
        self.verdicts = verdicts
        self.calls = 0

    async def __call__(self, board: chess.Board, es_before: float) -> GradedQuestion | None:
        self.calls += 1
        verdict = self.verdicts.get(board.fen())
        return None if verdict is None else GradedQuestion(es_before=es_before, verdict=verdict)


def _threat(*moves: str) -> ThreatVerdict:
    return ThreatVerdict(verdict="threat", moves=tuple(moves), lines=())


_NONE = ThreatVerdict(verdict="none", moves=(), lines=())


def _prepared_under_older_rules(
    questions: list[triage.ReportedQuestion],
) -> list[triage.ReportedQuestion]:
    """The seeded windows are of the current rules; a later rule can only fix an older window."""
    for question in questions:
        question.window_rules_version = THREAT_RULES_VERSION - 1
    return questions


async def _report(
    client: Any, session_id: int, position: int, idx: int, reason: str, **extra: Any
) -> None:
    response = await client.post(
        f"{BASE}/{session_id}/windows/{position}/reports",
        json={"question_idx": idx, "reason": reason, **extra},
    )
    assert response.status_code == 200, response.text


@pytest.mark.asyncio
async def test_triage_sorts_fixed_from_open_and_writes_the_sheet(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(threat_check_service, "search_arrow_line", _no_own_line)
    user_id, token = await ctx.user("tc-triage")
    # Five one-question windows, one per case, at plies 20 to 28.
    plies = [20, 22, 24, 26, 28]
    session_id = await open_session(
        ctx,
        user_id,
        [
            ([plies[0]], [_TWO_KEY]),  # not_a_threat, a key move leaves: fixed
            ([plies[1]], [_TWO_KEY]),  # answer_should_count, the arrow joins the key: fixed
            ([plies[2]], [Q_NONE]),  # threat_missed, still none: open
            ([plies[3]], [_TWO_KEY]),  # not_a_threat, key unchanged: open
            ([plies[4]], [Q_NONE]),  # threat_missed, the regrade fails: not regraded
        ],
    )
    outside = null_moves(plies[1])[-1]
    async with api_client(token) as client:
        for position in range(len(plies)):
            await begin(client, session_id, position)
            clock.advance(anim(1) + 1)
            if position == 1:
                graded = await answer(client, session_id, 1, "arrow", outside, position=position)
                assert graded.json()["result"] == "wrong_arrow"
            else:
                await answer(client, session_id, 1, "no_threat", position=position)
            await waste_better_move(client, session_id, position)
        await _report(client, session_id, 0, 1, "not_a_threat", comment="Not | a threat")
        await _report(client, session_id, 1, 1, "answer_should_count")
        await _report(client, session_id, 2, 1, "threat_missed", comment="The rook hangs.")
        await _report(client, session_id, 3, 1, "not_a_threat")
        await _report(client, session_id, 4, 1, "threat_missed")

    fens = [board_before(ply).fen() for ply in plies]
    key0, key1, key3 = (null_moves(ply)[:2] for ply in (plies[0], plies[1], plies[3]))
    regrade = _Regrade(
        {
            fens[0]: _threat(key0[0]),  # key0[1] left the key
            fens[1]: _threat(*key1, outside),  # the trainer's arrow scores now
            fens[2]: _NONE,
            fens[3]: _threat(*key3),
        }
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        questions = _prepared_under_older_rules(
            [q for q in await triage.load_reported(session) if q.fen in fens]
        )
    assert len(questions) == len(plies)
    items = await triage.triage(questions, regrade)
    assert regrade.calls == len(plies)
    by_fen = {item.question.fen: item.statuses for item in items}
    assert [by_fen[fen] for fen in fens] == [
        ("fixed",),
        ("fixed",),
        ("open",),
        ("open",),
        ("not_regraded",),
    ]

    sheet = triage.render(items, db="test", today=_TODAY)
    assert "| Not a real threat | 2 | 1 | 1 | 0 |" in sheet
    assert "| The solution missed a threat | 2 | 0 | 1 | 1 |" in sheet
    assert "| My answer should count | 1 | 1 | 0 | 0 |" in sheet
    assert "## Fixed by a later rule (2 questions)" in sheet
    assert "## Still open: rule candidates (2 questions)" in sheet
    assert "## Not regraded (1 questions)" in sheet
    # The open entries are sheet entries with the reason, the comment and a label line.
    open_part = sheet[sheet.index("## Still open") :]
    assert open_part.count("\nLabel:") == 2
    assert "| The solution missed a threat | open |" in open_part and "The rook hangs." in open_part
    assert "https://lichess.org/analysis/standard/" in open_part
    # A fixed question is not on the sheet; a pipe in a comment cannot break a table.
    assert "Not \\| a threat" not in open_part
    assert all(f"`{item.question.item_id}`" in sheet for item in items)


@pytest.mark.asyncio
async def test_a_changed_verdict_fixes_any_reason_and_reports_on_one_question_are_grouped(
    ctx: Ctx, clock: Clock
) -> None:
    owner_id, owner_token = await ctx.user("tc-triage-a")
    session_id = await open_session(ctx, owner_id, [([30], [Q_NONE])])
    async with api_client(owner_token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        await answer(client, session_id, 1, "no_threat")
        await waste_better_move(client, session_id)
        await _report(client, session_id, 0, 1, "threat_missed")
    fen = board_before(30).fen()
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        questions = _prepared_under_older_rules(
            [q for q in await triage.load_reported(session) if q.fen == fen]
        )
    assert len(questions) == 1 and len(questions[0].reports) == 1
    report = questions[0].reports[0]
    assert report.reason == "threat_missed" and report.result is not None
    # The current rules now see a threat here: fixed, whatever the reason.
    items = await triage.triage(questions, _Regrade({fen: _threat(null_moves(30)[0])}))
    assert items[0].statuses == ("fixed",)
    # An answer that scored before is not "fixed" by scoring again.
    still = triage.report_status(
        questions[0],
        triage.Report("answer_should_count", None, 1, report.answer, None, report.result),
        _NONE,
    )
    assert still == "open"


# ---------------------------------------------------------------------------
# Review findings (Phase 282, D7)
# ---------------------------------------------------------------------------

_KEY = ("e2e4", "d2d4")
_SMALLER = "g1f3"


def _question(rules_version: int) -> triage.ReportedQuestion:
    return triage.ReportedQuestion(
        window_id=1,
        question_idx=1,
        fen=chess.STARTING_FEN,
        es_before=0.5,
        old_verdict="threat",
        old_key=_KEY,
        old_lines=[],
        window_rules_version=rules_version,
    )


def _arrow_report(reason: triage.Reason, arrow: str, result: AnswerResult) -> triage.Report:
    return triage.Report(reason, None, 1, AnswerKind.ARROW, arrow, result)


def test_a_window_of_the_current_rules_is_never_fixed() -> None:
    """Regraded under the rules its key was made with, a difference is engine noise."""
    report = _arrow_report("not_a_threat", _KEY[0], AnswerResult.CAUGHT)
    older = triage.report_status(_question(THREAT_RULES_VERSION - 1), report, _NONE)
    current = triage.report_status(_question(THREAT_RULES_VERSION), report, _NONE)
    assert (older, current) == ("fixed", "open")


def test_a_smaller_threat_arrow_now_in_the_full_key_is_fixed() -> None:
    """It scored one point, which read as "scored before": its report stayed open."""
    report = _arrow_report("answer_should_count", _SMALLER, AnswerResult.SMALLER_THREAT)
    joined = triage.report_status(
        _question(THREAT_RULES_VERSION - 1), report, _threat(*_KEY, _SMALLER)
    )
    unchanged = triage.report_status(_question(THREAT_RULES_VERSION - 1), report, _threat(*_KEY))
    assert (joined, unchanged) == ("fixed", "open")
