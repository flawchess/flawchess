"""Disagree reports on Sparring turns (Phase 292): who can report what, and what the dashboard and the
triage script make of it. The searches are stubs (`tests/sparring_api.py`)."""

from __future__ import annotations

import datetime
from collections.abc import AsyncIterator
from typing import Any

import chess
import httpx
import pytest
import pytest_asyncio
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models.disagree_report import DisagreeReport
from app.models.game import Game
from app.models.sparring import SparringGame, SparringTurn
from app.models.threat_check import (
    AnswerResult,
    QuestionVerdict,
    ThreatCheckQuestion,
    ThreatCheckSessionWindow,
)
from app.models.user import User
from app.services import sparring_live
from app.services.activity_disagree_reports import fetch_disagree_reports
from app.services.sparring_service import report_reasons
from app.services.threat_check_rules import THREAT_RULES_VERSION
from app.services.threat_grader import ThreatVerdict
from app.services.threat_search import GradedQuestion
from scripts.threat_check import triage_reports as triage
from tests.blunder_check_seed import register_user
from tests.sparring_api import BASE, ELSEWHERE, GAME, KEY, Graders, Player, grade
from tests.threat_check_seed import seed_served_windows

_THREAT = ["not_a_threat", "threat_missed", "answer_should_count"]
_GUESS, _MOVE, _OTHER = "critical_guess_wrong", "move_good_enough", "other"


@pytest.fixture
def graders(monkeypatch: pytest.MonkeyPatch) -> Graders:
    stubs = Graders()
    for name in ("grade_turn", "grade_move", "grade_arrow"):
        monkeypatch.setattr(sparring_live, name, getattr(stubs, name))
    monkeypatch.setattr(sparring_live, "CRITICAL_DECOY_SHARE", 0.0)
    return stubs


@pytest_asyncio.fixture
async def player(test_engine, graders: Graders) -> AsyncIterator[Player]:
    user_id, token = await register_user("reports", beta=False, test_engine=test_engine)
    yield Player(test_engine, user_id, token)
    maker = async_sessionmaker(test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        for model in (SparringGame, Game):
            await session.execute(delete(model).where(model.user_id == user_id))


async def _report(
    player: Player, game_id: int, ply: int, reason: str, **extra: Any
) -> httpx.Response:
    path = f"{BASE}/review/{game_id}/turns/{ply}/report"
    return await player.call("POST", path, {"reason": reason, **extra})


async def _review(player: Player, game_id: int) -> dict[int, dict[str, Any]]:
    response = await player.call("GET", f"{BASE}/review/{game_id}")
    assert response.status_code == 200, response.text
    return {turn["ply"]: turn for turn in response.json()["turns"]}


async def _stored(player: Player) -> list[DisagreeReport]:
    async with async_sessionmaker(player.test_engine, expire_on_commit=False)() as session:
        stmt = select(DisagreeReport).where(DisagreeReport.user_id == player.user_id)
        return list((await session.execute(stmt.order_by(DisagreeReport.id))).scalars().all())


async def _lost_game(player: Player, graders: Graders) -> int:
    """16: full points. 18: a wrong arrow. 20: several parts lost at a critical position."""
    graders.by_ply = {20: grade(critical=True)}
    graders.drops = {GAME[20]: 0.07}
    game = await player.new_game()
    await player.play_turn(game, 16)
    await player.play_turn(game, 18, ELSEWHERE)
    await player.play_turn(game, 20, guessed_critical=False)
    return await player.finish(game)


# ---------------------------------------------------------------------------
# What can be disagreed with (AC-5)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("values", "reasons"),
    [
        ({}, []),
        ({"threat_result": AnswerResult.MISSED}, [*_THREAT, _OTHER]),
        ({"threat_result": AnswerResult.SMALLER_THREAT}, [*_THREAT, _OTHER]),
        ({"guessed_critical": False}, [_GUESS, _OTHER]),
        ({"guessed_critical": True, "move_drop": 0.07}, [_MOVE, _OTHER]),
        ({"guessed_critical": False, "move_drop": 0.07}, [_GUESS, _MOVE, _OTHER]),
        ({"move_drop": 0.3}, [_MOVE, _OTHER]),
        # D-17: the blunder is 0 of 0 here, nothing was left to take back.
        ({"threat_result": AnswerResult.MISSED, "move_drop": 0.3}, [*_THREAT, _MOVE, _OTHER]),
        # The grade of the move, or of the whole turn, is still on its way.
        ({"threat_result": AnswerResult.MISSED, "move_drop": None}, []),
        ({"threat_result": None, "graded_at": None, "verdict": None}, []),
    ],
    ids=[
        "full",
        "threat",
        "smaller-threat",
        "guess",
        "critical-move",
        "guess-and-move",
        "blunder",
        "blunder-after-a-wrong-answer",
        "move-pending",
        "turn-pending",
    ],
)
def test_the_reasons_follow_what_was_lost(values: dict[str, Any], reasons: list[str]) -> None:
    turn = SparringTurn(
        **{
            "ply": 16,
            "graded_at": datetime.datetime.now(datetime.UTC),
            "es": 0.5,
            "top_moves": [{"uci": "a2a4", "es": 0.5}, {"uci": "b2b4", "es": 0.3}],
            "verdict": int(QuestionVerdict.THREAT),
            "threat_result": AnswerResult.CAUGHT,
            "answer": 0,
            "arrow_uci": KEY,
            "key_ucis": KEY,
            "answer_void": False,
            "is_critical": True,
            "guessed_critical": None,
            "move_uci": "a2a3",
            "move_drop": 0.0,
            **values,
        }
    )
    game = SparringGame(check_threat=True, check_critical=True, check_blunder=True)
    assert report_reasons(game, turn) == reasons


# ---------------------------------------------------------------------------
# The endpoint (AC-3, AC-4, AC-6, AC-12)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_turn_is_reported_once_and_the_review_shows_it(
    player: Player, graders: Graders
) -> None:
    game_id = await _lost_game(player, graders)
    turns = await _review(player, game_id)
    assert {ply: turn["report_reasons"] for ply, turn in turns.items()} == {
        16: [],
        18: [*_THREAT, _OTHER],
        20: [_GUESS, _MOVE, _OTHER],
    }
    assert all(turn["report"] is None for turn in turns.values())

    first = await _report(player, game_id, 18, "not_a_threat", comment="  pinned \x00 ")
    assert (first.status_code, first.json()) == (
        200,
        {"reason": "not_a_threat", "comment": "pinned"},
    )
    second = await _report(player, game_id, 18, _OTHER, comment="The board is upside down.")
    assert second.status_code == 200
    assert (await _report(player, game_id, 20, _GUESS, comment=" ")).status_code == 200

    rows = await _stored(player)
    assert [(r.reason, r.comment, r.rules_version) for r in rows] == [
        (_OTHER, "The board is upside down.", THREAT_RULES_VERSION),
        (_GUESS, None, THREAT_RULES_VERSION),
    ]
    turns = await _review(player, game_id)
    assert turns[18]["report"] == {"reason": _OTHER, "comment": "The board is upside down."}
    assert turns[20]["report"] == {"reason": _GUESS, "comment": None}
    # A report changes no points.
    assert turns[18]["points"]["scored"] == 0


@pytest.mark.asyncio
async def test_what_cannot_be_reported(player: Player, graders: Graders, test_engine) -> None:
    game_id = await _lost_game(player, graders)

    not_offered = [
        await _report(player, game_id, 16, "not_a_threat"),  # full points
        await _report(player, game_id, 16, _OTHER, comment="x"),
        await _report(player, game_id, 18, _GUESS),  # only the threat was lost
        await _report(player, game_id, 20, "not_a_threat"),  # only the guess and the move were
    ]
    assert [(r.status_code, r.json()["detail"]) for r in not_offered] == [
        (409, "not_reportable")
    ] * len(not_offered)
    invalid = [
        await _report(player, game_id, 18, _OTHER),
        await _report(player, game_id, 18, _OTHER, comment=" \x00 "),
        await _report(player, game_id, 18, "too_hard"),
        await _report(player, game_id, 18, "not_a_threat", comment="x" * 501),
    ]
    assert [r.status_code for r in invalid] == [422] * len(invalid)
    assert (await _report(player, game_id, 24, "not_a_threat")).status_code == 404
    user_id, token = await register_user("reports-peek", beta=False, test_engine=test_engine)
    peek = Player(test_engine, user_id, token)
    assert (await _report(peek, game_id, 18, "not_a_threat")).status_code == 404
    async with async_sessionmaker(test_engine)() as session, session.begin():
        await session.execute(
            update(SparringGame)
            .where(SparringGame.game_id == game_id)
            .values(status="abandoned", outcome=None, finished_at=None)
        )
    assert (await _report(player, game_id, 18, "not_a_threat")).status_code == 404
    assert await _stored(player) == [] and await _stored(peek) == []


@pytest.mark.asyncio
async def test_a_turn_still_being_graded_is_refused(player: Player, graders: Graders) -> None:
    game_id = await _lost_game(player, graders)
    async with async_sessionmaker(player.test_engine)() as session, session.begin():
        ids = select(SparringGame.id).where(SparringGame.game_id == game_id)
        await session.execute(
            update(SparringTurn)
            .where(SparringTurn.sparring_game_id.in_(ids), SparringTurn.ply == 18)
            .values(move_drop=None)
        )
    assert (await _review(player, game_id))[18]["report_reasons"] == []
    refused = await _report(player, game_id, 18, "not_a_threat")
    assert (refused.status_code, refused.json()["detail"]) == (409, "not_reportable")


@pytest.mark.asyncio
async def test_a_report_stays_with_the_sparring_game(player: Player, graders: Graders) -> None:
    """Deleting the Library game leaves it, deleting the Sparring game takes it along."""
    game_id = await _lost_game(player, graders)
    await _report(player, game_id, 18, "not_a_threat")
    maker = async_sessionmaker(player.test_engine)
    async with maker() as session, session.begin():
        await session.execute(delete(Game).where(Game.id == game_id))
    assert len(await _stored(player)) == 1
    async with maker() as session, session.begin():
        await session.execute(delete(SparringGame).where(SparringGame.user_id == player.user_id))
    assert await _stored(player) == []


@pytest.mark.asyncio
async def test_a_report_goes_with_the_account(player: Player, graders: Graders) -> None:
    game_id = await _lost_game(player, graders)
    await _report(player, game_id, 18, "not_a_threat")
    async with async_sessionmaker(player.test_engine)() as session, session.begin():
        await session.execute(delete(User).where(User.id == player.user_id))
    assert await _stored(player) == []


# ---------------------------------------------------------------------------
# The dashboard and the triage script (AC-10, AC-11)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_the_dashboard_row_has_what_the_turn_was_graded_on(
    player: Player, graders: Graders
) -> None:
    game_id = await _lost_game(player, graders)
    await _report(player, game_id, 18, "not_a_threat", comment="<b>why</b>")
    await _report(player, game_id, 20, _MOVE)
    async with player.test_engine.connect() as conn:
        rows = await fetch_disagree_reports(conn, datetime.date(2000, 1, 1), None)
    mine = [row for row in rows if row["user_id"] == player.user_id]
    assert [(row["ply"], row["source"]) for row in mine] == [(20, "sparring"), (18, "sparring")]

    board = chess.Board()
    for uci in GAME[:18]:
        board.push_uci(uci)
    passed = board.copy()
    passed.push(chess.Move.null())
    wrong = mine[1]
    assert (wrong["game_id"], wrong["player"], wrong["fen"]) == (game_id, "white", board.fen())
    assert wrong["pass_fen"] == passed.fen()
    assert (wrong["verdict"], wrong["key"]) == ("threat", [passed.san(chess.Move.from_uci(KEY))])
    assert (wrong["arrow"], wrong["result"]) == (
        passed.san(chess.Move.from_uci(ELSEWHERE)),
        "wrong_arrow",
    )
    assert wrong["comment"] == "<b>why</b>"
    turn = mine[0]["turn"]
    assert turn is not None
    for uci in GAME[18:20]:
        board.push_uci(uci)
    assert turn["move"] == board.san(chess.Move.from_uci(GAME[20]))
    assert turn["best_move"] == "a4"
    assert (turn["guessed_one"], turn["is_critical"]) == (False, True)
    assert turn["move_drop"] == pytest.approx(0.07)
    assert (turn["points_scored"], turn["points_possible"]) == (4, 6)


@pytest.mark.asyncio
async def test_the_reports_of_both_modes_are_one_list_newest_first(
    player: Player, graders: Graders
) -> None:
    game_id = await _lost_game(player, graders)
    await _report(player, game_id, 18, "not_a_threat")
    await _report(player, game_id, 20, _MOVE)
    now = datetime.datetime.now(datetime.UTC)
    older, newer = await _stored(player)
    async with async_sessionmaker(player.test_engine)() as session, session.begin():
        await session.execute(
            update(DisagreeReport)
            .where(DisagreeReport.id == older.id)
            .values(created_at=now - datetime.timedelta(hours=2))
        )
        await session.execute(
            update(DisagreeReport).where(DisagreeReport.id == newer.id).values(created_at=now)
        )
        session_id = await seed_served_windows(
            session, player.user_id, ended_at=now, count=1, scored=0, possible=1
        )
        served = (
            await session.execute(
                select(ThreatCheckSessionWindow).where(
                    ThreatCheckSessionWindow.session_id == session_id
                )
            )
        ).scalar_one()
        session.add(
            ThreatCheckQuestion(
                window_id=served.window_id,
                idx=1,
                ply=1,
                es_before=0.5,
                verdict=int(QuestionVerdict.NONE),
                key_ucis="",
                lines=[],
            )
        )
        session.add(
            DisagreeReport(
                user_id=player.user_id,
                session_window_id=served.id,
                question_idx=1,
                reason="threat_missed",
                rules_version=THREAT_RULES_VERSION,
                created_at=now - datetime.timedelta(hours=1),
            )
        )
    async with player.test_engine.connect() as conn:
        rows = await fetch_disagree_reports(conn, datetime.date(2000, 1, 1), None)
    sources = [row["source"] for row in rows if row["user_id"] == player.user_id]
    assert sources == ["sparring", "threat_check", "sparring"]


@pytest.mark.asyncio
async def test_a_turn_without_a_threat_grade_has_no_key_and_no_pass(
    player: Player, graders: Graders
) -> None:
    graders.drops = {GAME[16]: 0.3}
    game = await player.new_game(check_threat=False)
    await player.play_turn(game, 16)
    game_id = await player.finish(game)
    assert (await _report(player, game_id, 16, _MOVE)).status_code == 200
    assert (await _stored(player))[0].rules_version is None
    async with player.test_engine.connect() as conn:
        rows = await fetch_disagree_reports(conn, datetime.date(2000, 1, 1), None)
    row = next(row for row in rows if row["user_id"] == player.user_id)
    assert (row["verdict"], row["pass_fen"], row["key"], row["rules_version"]) == (
        None,
        None,
        [],
        None,
    )


async def _triage_questions(player: Player) -> list[triage.ReportedQuestion]:
    ids = [turn.id for turn in await _all_turns(player)]
    async with async_sessionmaker(player.test_engine)() as session:
        questions = await triage.load_reported(session)
    return [q for q in questions if q.item_id in {f"report-s{turn_id}" for turn_id in ids}]


async def _all_turns(player: Player) -> list[SparringTurn]:
    async with async_sessionmaker(player.test_engine, expire_on_commit=False)() as session:
        stmt = (
            select(SparringTurn)
            .join(SparringGame, SparringGame.id == SparringTurn.sparring_game_id)
            .where(SparringGame.user_id == player.user_id)
        )
        return list((await session.execute(stmt)).scalars().all())


@pytest.mark.asyncio
async def test_the_triage_reads_the_reports_about_a_threat(
    player: Player, graders: Graders
) -> None:
    """D-09: a report about the guess is not read, one about the threat of the same turn is."""
    graders.by_ply = {20: grade(critical=True)}
    game = await player.new_game()
    await player.play_turn(game, 20, ELSEWHERE, guessed_critical=False)
    game_id = await player.finish(game)
    assert (await _report(player, game_id, 20, _GUESS)).status_code == 200
    assert await _triage_questions(player) == []

    assert (await _report(player, game_id, 20, "not_a_threat", comment="why")).status_code == 200
    (question,) = await _triage_questions(player)
    assert (question.old_verdict, question.old_key) == ("threat", (KEY,))
    assert question.fen.split()[1] == "w"
    (report,) = question.reports
    assert (report.reason, report.result) == ("not_a_threat", AnswerResult.WRONG_ARROW)

    question.rules_version = THREAT_RULES_VERSION - 1
    same = ThreatVerdict(verdict="threat", moves=(KEY,), lines=())
    gone = ThreatVerdict(verdict="none", moves=(), lines=())
    assert triage.report_status(question, report, same) == "open"
    assert triage.report_status(question, report, gone) == "fixed"
    # A search that was cut off differs from a full one without any new rule.
    question.unclear_reason = "node_cap"
    assert triage.report_status(question, report, gone) == "open"

    async def regrade(board: chess.Board, es_before: float) -> GradedQuestion:
        return GradedQuestion(es_before=es_before, verdict=same)

    items = await triage.triage([question], regrade)
    sheet = triage.render(items, db="test", today=datetime.date(2027, 1, 2))
    assert (
        f"`{question.item_id}`" in sheet and "Sparring counted it as unclear: `node_cap`" in sheet
    )


def test_a_threat_the_mode_does_not_ask_for_is_compared_as_a_threat() -> None:
    """Otherwise every such report would read "fixed" after the next rules version."""
    game = SparringGame(moves=" ".join(GAME[:16]))
    verdicts = {}
    for reason in ("maia_cut", "engine_only", "node_cap"):
        turn = SparringTurn(
            id=1,
            ply=16,
            es=0.5,
            verdict=int(QuestionVerdict.UNCLEAR),
            key_ucis=KEY,
            unclear_reason=reason,
            threat_rules_version=THREAT_RULES_VERSION - 1,
        )
        question = triage._sparring_question(game, turn)
        assert question is not None
        verdicts[reason] = question.old_verdict
    assert verdicts == {"maia_cut": "threat", "engine_only": "threat", "node_cap": "unclear"}
