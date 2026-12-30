"""Threat Check API: sessions, answers, grading, solution and preparation (Phase 273).

AC-6 one session ahead, AC-7 origin mix and pool, AC-8 grading and scoring, AC-9 the key stays on
the server. Windows are seeded directly from the Blunder Check seed game, so no
engine runs; preparation runs with a stub grader. Background scheduling is replaced by a recorder.
"""

from __future__ import annotations

import asyncio
import datetime
import random
from collections.abc import Iterator, Sequence
from types import SimpleNamespace
from typing import Any, cast

import chess
import pytest
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.models.game import Game
from app.models.game_flaw import GameFlaw
from app.models.threat_check import (
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckSessionWindow,
    ThreatCheckWindow,
)
from app.models.user import User
from app.repositories import threat_check_repository as repo
from app.repositories.train_leaderboard_repository import fetch_week_tc_aggregates
from app.routers import threat_check as threat_check_router
from app.services import threat_check_prep as prep
from app.services.tactic_detector import TacticMotifInt
from app.services.threat_check_rules import (
    ANSWER_GRACE_MS,
    MAX_OWN_PREP_BATCHES,
    FEEDBACK_HOLD_MS,
    BETTER_MOVE_POINTS,
    NO_THREAT_POINTS,
    SMALLER_THREAT_POINTS,
    QUESTION_SECONDS,
    THREAT_CHECK_SESSION_WINDOWS,
    THREAT_POINTS,
    UNCLEAR_POINTS,
    WINDOW_MIN_QUESTIONS,
)
from app.services.threat_check_windows import SlotPlan
from app.services.train_leaderboard import score_percent
from app.services import threat_check_service, threat_overlay, threat_search
from app.services.engine import PvLine
from app.services.threat_grader import GradedLine, LineKind
from app.services.threat_search import GradedQuestion
from tests.blunder_check_seed import (
    delete_games,
)
from tests.threat_check_seed import (
    SEED_UCIS,
    SeedQuestion,
    insert_windows,
    new_window,
    null_moves,
    set_refutation_pv,
)
from tests.threat_check_api import (
    T0,
    BASE,
    KEY_FIELDS,
    Q_NONE,
    Q_THREAT,
    Q_UNCLEAR,
    Clock,
    Ctx,
    Scheduled,
    StubGrader,
    anim,
    answer,
    begin,
    api_client,
    count,
    keys,
    no_refill,
    open_session,
    set_train_settings,
    pool_windows,
    waste_better_move,
)

pytestmark = pytest.mark.usefixtures("scheduled")

# `game_flaws.severity` of a mistake (a blunder is 2).
_MISTAKE_SEVERITY = 1


# 273 AC-10 (beta only) ended with Phase 282 D-21: the session routes are open to everyone, see
# tests/routers/test_threat_check_launch.py. `position-threats` is for admins (below).


# ---------------------------------------------------------------------------
# AC-8: grading and scoring, AC-9: the key stays on the server
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_correct_answers_walk_the_window_and_never_leak_the_key(
    ctx: Ctx, clock: Clock
) -> None:
    user_id, token = await ctx.user("tc-walk")
    plies = [20, 22, 24]
    session_id = await open_session(ctx, user_id, [(plies, [Q_NONE, Q_UNCLEAR, Q_THREAT])])
    async with api_client(token) as client:
        start = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert start["awaiting_ready"] is True and start["prompt"] is None
        begun = (await client.post(f"{BASE}/{session_id}/windows/0/begin")).json()
        assert not keys(begun) & KEY_FIELDS
        prompt = begun["prompt"]
        assert prompt["question_idx"] == 1
        assert prompt["path_ucis"] == SEED_UCIS[19:20]
        # The open question's key is refused (AC-9).
        refused = await client.get(f"{BASE}/{session_id}/windows/0/solution")
        assert refused.status_code == 409
        clock.advance(anim(1) + 2)
        first = await answer(client, session_id, 1, "no_threat")
        body = first.json()
        assert body["result"] == "correct_none" and body["points_awarded"] == NO_THREAT_POINTS
        assert not keys(body) & KEY_FIELDS
        assert body["next_prompt"]["path_ucis"] == SEED_UCIS[19:22]
        clock.advance(anim(2) + 2)
        near = null_moves(22)[0]
        second = (await answer(client, session_id, 2, "arrow", near)).json()
        assert second["result"] == "accepted_unclear"
        assert second["points_awarded"] == UNCLEAR_POINTS
        clock.advance(anim(2) + 2)
        third = (await answer(client, session_id, 3, "arrow", null_moves(24)[0])).json()
        assert third["result"] == "caught" and third["points_awarded"] == THREAT_POINTS
        assert third["window_ended"] is True and third["outcome"] == "cleared"
        assert third["window_points"] == NO_THREAT_POINTS + UNCLEAR_POINTS + THREAT_POINTS
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        assert [q["verdict"] for q in solution["questions"]] == ["none", "unclear", "threat"]
        assert solution["is_own"] is True
        assert solution["played_uci"] == SEED_UCIS[24]
        # D-40: Analyze opens the game at the question on screen, each with its own game ply
        # (the last one is the position before the blunder).
        assert solution["game_id"] is not None
        assert [q["ply"] for q in solution["questions"]] == [20, 22, 24]


@pytest.mark.asyncio
async def test_foreign_solution_names_the_game_and_its_moves_without_a_cost(
    ctx: Ctx, clock: Clock
) -> None:
    # D-40, D-42 (UAT): a foreign window opens its game too and shows what was played there.
    user_id, token = await ctx.user("tc-foreign-solution")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])], is_own=False)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        await answer(client, session_id, 1, "no_threat")
        clock.advance(anim(2) + 2)
        missed = (await answer(client, session_id, 2, "no_threat")).json()
        assert missed["outcome"] == "missed"
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        assert solution["is_own"] is False
        assert solution["game_id"] is not None
        assert [q["ply"] for q in solution["questions"]] == [20, 22]
        assert solution["played_uci"] == SEED_UCIS[22]
        assert solution["refutation_uci"] == SEED_UCIS[23]
        assert solution["played_cost"] is None


@pytest.mark.asyncio
@pytest.mark.parametrize("is_own", [True, False])
async def test_solution_carries_neutral_game_info_for_a_foreign_window_only(
    ctx: Ctx, clock: Clock, is_own: bool
) -> None:
    # Phase 282 D-37: the date without the time, and nothing that names the owner.
    user_id, token = await ctx.user("tc-game-info")
    session_id = await open_session(ctx, user_id, [([20], [Q_THREAT])], is_own=is_own)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        # The seeded window's player is white: the rating must be theirs, not the opponent's.
        await session.execute(
            update(Game)
            .where(Game.id == ctx.game_ids[-1])
            .values(
                user_color="white",
                white_rating=1510,
                black_rating=1777,
                time_control_str="300+0",
                time_control_bucket="blitz",
                played_at=datetime.datetime(2026, 3, 4, 21, 17, 5, tzinfo=datetime.timezone.utc),
            )
        )
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        await answer(client, session_id, 1, "no_threat")
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
    assert solution["is_own"] is is_own
    expected = {
        "time_control_str": "300+0",
        "time_control_bucket": "blitz",
        "played_at": "2026-03-04T00:00:00Z",
        "mover_rating": 1510,
    }
    assert solution["game_info"] == (None if is_own else expected)


@pytest.mark.asyncio
async def test_the_solution_of_a_sequence_with_mistakes_lists_every_question(
    ctx: Ctx, clock: Clock
) -> None:
    """Phase 283 AC-5, AC-9: a wrong answer shows no key (the solution stays closed while the
    sequence is played), and the solution then holds every question with the trainer's answer."""
    user_id, token = await ctx.user("tc-mistakes-solution")
    session_id = await open_session(ctx, user_id, [([20, 22, 24], [Q_THREAT, Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        missed = (await answer(client, session_id, 1, "no_threat")).json()
        assert missed["result"] == "missed" and not (keys(missed) & KEY_FIELDS)
        closed = await client.get(f"{BASE}/{session_id}/windows/0/solution")
        assert closed.status_code == 409
        clock.advance(anim(2) + 2)
        alarm = (await answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert alarm["result"] == "false_alarm" and not (keys(alarm) & KEY_FIELDS)
        clock.advance(anim(2) + 2)
        last = (await answer(client, session_id, 3, "arrow", null_moves(24)[0])).json()
        assert last["result"] == "caught" and last["window_ended"] is True
        # The first wrong answer names the sequence (D-05).
        assert last["outcome"] == "missed"
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
    assert [q["ply"] for q in solution["questions"]] == [20, 22, 24]
    assert [q["result"] for q in solution["questions"]] == ["missed", "false_alarm", "caught"]
    assert [q["answer"] for q in solution["questions"]] == ["no_threat", "arrow", "arrow"]
    assert solution["outcome"] == "missed"
    assert solution["window_points"] == THREAT_POINTS
    assert solution["points_possible"] == 2 * THREAT_POINTS + NO_THREAT_POINTS + BETTER_MOVE_POINTS


@pytest.mark.asyncio
async def test_anchor_solution_carries_the_game_blunder_as_a_flaw(ctx: Ctx, clock: Clock) -> None:
    # UAT: the avatar names what the game blunder allowed, as Blunder Check does.
    user_id, token = await ctx.user("tc-game-flaw")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])], blunder_ply=22)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        await session.execute(
            update(GameFlaw)
            .where(GameFlaw.game_id == ctx.game_ids[-1], GameFlaw.ply == 22)
            .values(
                allowed_tactic_motif=int(TacticMotifInt.FORK),
                allowed_tactic_confidence=90,
                allowed_tactic_depth=0,
            )
        )
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        await answer(client, session_id, 1, "no_threat")
        clock.advance(anim(2) + 2)
        await answer(client, session_id, 2, "no_threat")
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        assert solution["played_uci"] == SEED_UCIS[22]
        assert solution["game_flaw"]["allowed_tactic"] == {"motif": "fork", "depth": 0}
        assert solution["game_flaw"]["missed_tactic"] is None


@pytest.mark.asyncio
async def test_any_accepted_arrow_of_a_multi_answer_threat(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-multi")
    session_id = await open_session(ctx, user_id, [([20], [SeedQuestion("threat", 2)])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        second_key = null_moves(20)[1]
        body = (await answer(client, session_id, 1, "arrow", second_key)).json()
        assert body["result"] == "caught"


@pytest.mark.asyncio
async def test_an_arrow_on_a_win_as_strong_as_the_key_scores_a_smaller_threats_points(
    ctx: Ctx, clock: Clock
) -> None:
    """Rule round 10 (Disagree reports 5 and 22): it was a wrong arrow and ended the window."""
    user_id, token = await ctx.user("tc-close")
    question = SeedQuestion("threat", key_count=1, smaller_count=1, close=True)
    session_id = await open_session(ctx, user_id, [([20, 22], [question, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        body = (await answer(client, session_id, 1, "arrow", null_moves(20)[1])).json()
        assert (body["result"], body["points_awarded"]) == ("smaller_threat", SMALLER_THREAT_POINTS)
        assert body["window_ended"] is False


@pytest.mark.asyncio
async def test_an_arrow_on_a_smaller_threat_scores_one_point_and_the_window_goes_on(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """D-70: the drill asks for the biggest threat. A smaller one drawn instead is a real threat
    seen: one point, no search of the arrow (it is a graded line), and the next question comes."""
    searched: list[str] = []

    async def _no_search(*args: object, **kwargs: object) -> None:
        searched.append("search")

    monkeypatch.setattr(threat_check_service, "search_arrow_line", _no_search)
    user_id, token = await ctx.user("tc-smaller")
    question = SeedQuestion("threat", key_count=1, smaller_count=1)
    session_id = await open_session(ctx, user_id, [([20, 22], [question, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        smaller = null_moves(20)[1]
        body = (await answer(client, session_id, 1, "arrow", smaller)).json()
        assert body["result"] == "smaller_threat"
        assert body["points_awarded"] == SMALLER_THREAT_POINTS
        assert body["window_ended"] is False and body["outcome"] is None
        assert body["next_prompt"]["question_idx"] == 2
        assert searched == []
        clock.advance(2)
        last = (await answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert last["result"] == "caught" and last["outcome"] == "cleared"
        await waste_better_move(client, session_id)
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
        assert finished["session_points"] == SMALLER_THREAT_POINTS + THREAT_POINTS
        assert finished["points_possible"] == 2 * THREAT_POINTS + BETTER_MOVE_POINTS
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        first = solution["questions"][0]
        assert (first["result"], first["points_awarded"]) == (
            "smaller_threat",
            SMALLER_THREAT_POINTS,
        )
        # The key stays the biggest threat; the smaller one is a line flagged as such.
        assert smaller not in first["key_ucis"]
        assert [line["smaller"] for line in first["lines"]] == [False, True]


@pytest.mark.asyncio
async def test_unclear_accepts_no_threat(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-unclear")
    session_id = await open_session(ctx, user_id, [([20], [Q_UNCLEAR])])
    async with api_client(token) as client:
        await begin(client, session_id)
        body = (await answer(client, session_id, 1, "no_threat")).json()
        assert body["result"] == "accepted_unclear" and body["points_awarded"] == UNCLEAR_POINTS


class _OwnLineSearch:
    """Stub of the restricted search of a drawn move (D-48): a line of the given kind, counted."""

    def __init__(self, kind: LineKind | None) -> None:
        self.kind = kind
        self.calls: list[str] = []

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        self.calls.append(arrow_uci)
        if self.kind is None:
            return None
        return GradedLine(
            move=arrow_uci,
            pv=(arrow_uci,),
            es_after=es_before - 0.2,
            gain=0.2,
            material=3,
            mate_ply=None,
            win_depth=3,
            kind=self.kind,
        )


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "own_kind", "expected", "points"),
    [
        (Q_THREAT, "threat", "caught", THREAT_POINTS),
        (Q_THREAT, "near", "wrong_arrow", 0),
        (Q_THREAT, None, "wrong_arrow", 0),
        (Q_UNCLEAR, "threat", "accepted_unclear", UNCLEAR_POINTS),
        (Q_UNCLEAR, "quiet", "false_alarm", 0),
        (Q_NONE, "near", "accepted_unclear", 1),
        (Q_NONE, "quiet", "false_alarm", 0),
    ],
)
async def test_arrow_outside_the_key_is_graded_by_its_own_line(
    ctx: Ctx,
    clock: Clock,
    monkeypatch: pytest.MonkeyPatch,
    question: SeedQuestion,
    own_kind: LineKind | None,
    expected: str,
    points: int,
) -> None:
    """D-48: a qualifying move below the key's MultiPV lines was graded a wrong arrow."""
    search = _OwnLineSearch(own_kind)
    monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
    user_id, token = await ctx.user("tc-own-line")
    session_id = await open_session(ctx, user_id, [([20], [question])])
    async with api_client(token) as client:
        await begin(client, session_id)
        arrow = null_moves(20)[-1]
        body = (await answer(client, session_id, 1, "arrow", arrow)).json()
        assert body["result"] == expected and body["points_awarded"] == points
        assert search.calls == [arrow]
        await waste_better_move(client, session_id)
        solution = (await client.get(f"{BASE}/{session_id}/windows/0/solution")).json()
        shown = solution["questions"][0]
        # The drawn move is named as a threat only when it was a catch; the answer's search is
        # reused, never repeated, unless it failed.
        assert (arrow in shown["key_ucis"]) is (expected == "caught")
        assert (shown["arrow_line"] is not None) is (own_kind is not None)
        assert len(search.calls) == (2 if own_kind is None else 1)


@pytest.mark.asyncio
async def test_keyed_arrow_and_no_threat_spend_no_search(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    search = _OwnLineSearch("threat")
    monkeypatch.setattr(threat_check_service, "search_arrow_line", search)
    user_id, token = await ctx.user("tc-no-search")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_THREAT, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        first = (await answer(client, session_id, 1, "arrow", null_moves(20)[0])).json()
        assert first["result"] == "caught"
        clock.advance(anim(2) + 1)
        second = (await answer(client, session_id, 2, "no_threat")).json()
        assert second["result"] == "missed"
        assert search.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("question", "kind", "arrow_index", "expected"),
    [
        (Q_THREAT, "no_threat", None, "missed"),
        (Q_THREAT, "arrow", -1, "wrong_arrow"),
        (Q_NONE, "arrow", 0, "false_alarm"),
        (Q_UNCLEAR, "arrow", -1, "false_alarm"),
        (Q_NONE, "timeout", None, "timeout"),
    ],
)
async def test_a_wrong_answer_leaves_the_window_open_and_later_points_count(
    ctx: Ctx,
    clock: Clock,
    question: SeedQuestion,
    kind: str,
    arrow_index: int | None,
    expected: str,
) -> None:
    """Phase 283 AC-1 to AC-3: every kind of wrong answer scores nothing and the next question is
    asked; the window ends with its last answer, named after its first wrong one."""
    user_id, token = await ctx.user("tc-wrong")
    session_id = await open_session(ctx, user_id, [([20, 22], [question, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        arrow = None if arrow_index is None else null_moves(20)[arrow_index]
        body = (await answer(client, session_id, 1, kind, arrow)).json()
        assert body["result"] == expected
        assert body["points_awarded"] == 0
        assert body["window_ended"] is False and body["outcome"] is None
        assert body["next_prompt"]["question_idx"] == 2
        assert body["better_move"] is None
        clock.advance(anim(2) + 2)
        last = (await answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert last["result"] == "caught" and last["points_awarded"] == THREAT_POINTS
        assert last["window_ended"] is True and last["outcome"] == expected
        assert last["window_points"] == THREAT_POINTS
        await waste_better_move(client, session_id)
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
        first_points = THREAT_POINTS if question.verdict == "threat" else 1
        possible = first_points + THREAT_POINTS + BETTER_MOVE_POINTS
        assert finished["points_possible"] == possible
        assert finished["session_points"] == THREAT_POINTS
        assert finished["score_pct"] == THREAT_POINTS * 100 // possible


@pytest.mark.asyncio
async def test_the_weekly_board_counts_the_points_scored_after_a_mistake(
    ctx: Ctx, clock: Clock
) -> None:
    """Phase 283 AC-11: the board sums the judged windows' points, and a window played through
    after a wrong first answer brings the points of its later questions."""
    user_id, token = await ctx.user("tc-board-after-mistake")
    session_id = await open_session(ctx, user_id, [([20, 22, 24], [Q_THREAT, Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + 1)
        assert (await answer(client, session_id, 1, "no_threat")).json()["result"] == "missed"
        clock.advance(anim(2) + 1)
        await answer(client, session_id, 2, "no_threat")
        clock.advance(anim(3) + 1)
        await answer(client, session_id, 3, "arrow", null_moves(24)[0])
        await waste_better_move(client, session_id)
    week_start = T0 - datetime.timedelta(days=T0.weekday(), hours=T0.hour)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        rows = await fetch_week_tc_aggregates(
            session, week_start=week_start, week_end=week_start + datetime.timedelta(days=7)
        )
    (mine,) = [row for row in rows if row.user_id == user_id]
    possible = 2 * THREAT_POINTS + NO_THREAT_POINTS + BETTER_MOVE_POINTS
    assert (mine.totals.points_scored, mine.totals.points_possible, mine.totals.windows) == (
        NO_THREAT_POINTS + THREAT_POINTS,
        possible,
        1,
    )


async def test_two_mistakes_keep_the_first_as_the_outcome_and_a_clean_run_is_cleared(
    ctx: Ctx, clock: Clock
) -> None:
    """Phase 283 AC-2 (D-05): the outcome is the kind of the first wrong answer, whatever follows,
    and "cleared" only when every answer passed."""
    user_id, token = await ctx.user("tc-outcome")
    specs = [
        ([20, 22, 24], [Q_NONE, Q_THREAT, Q_THREAT]),
        ([30, 32], [Q_NONE, Q_THREAT]),
    ]
    session_id = await open_session(ctx, user_id, specs)
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        first = (await answer(client, session_id, 1, "arrow", null_moves(20)[0])).json()
        clock.advance(anim(2) + 2)
        second = (await answer(client, session_id, 2, "no_threat")).json()
        clock.advance(anim(2) + 2)
        third = (await answer(client, session_id, 3, "timeout")).json()
        assert [first["result"], second["result"], third["result"]] == [
            "false_alarm",
            "missed",
            "timeout",
        ]
        assert third["window_ended"] is True and third["outcome"] == "false_alarm"
        await waste_better_move(client, session_id)
        await begin(client, session_id, 1)
        clock.advance(2)
        await answer(client, session_id, 1, "no_threat", position=1)
        clock.advance(anim(2) + 2)
        clean = (await answer(client, session_id, 2, "arrow", null_moves(32)[0], position=1)).json()
    assert clean["window_ended"] is True and clean["outcome"] == "cleared"


async def test_the_session_score_is_floored_like_the_board(ctx: Ctx, clock: Clock) -> None:
    """Bug fix (Phase 282 UAT): the end screen showed 33% for 46 of 140 points while the Score %
    board showed 32% for the same session. The result rounded to one decimal and the ring
    rounded that again; the board floors (`train_leaderboard.score_percent`), as Blunder Check
    does on both. 3 of 7 points is 42, not 43 (two questions and the better move)."""
    user_id, token = await ctx.user("tc-score-floor")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(2) + 2)
        missed = (await answer(client, session_id, 1, "timeout")).json()
        clock.advance(anim(2) + 2)
        caught = (await answer(client, session_id, 2, "arrow", null_moves(22)[0])).json()
        assert (missed["points_awarded"], caught["points_awarded"]) == (0, THREAT_POINTS)
        await waste_better_move(client, session_id)
        finished = (await client.post(f"{BASE}/{session_id}/finish")).json()
    assert (finished["session_points"], finished["points_possible"]) == (3, 7)
    assert finished["score_pct"] == score_percent(3, 7) == 42


@pytest.mark.asyncio
async def test_late_answer_is_a_timeout(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-late")
    session_id = await open_session(ctx, user_id, [([20], [Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(anim(1) + QUESTION_SECONDS + ANSWER_GRACE_MS / 1000 + 1)
        body = (await answer(client, session_id, 1, "no_threat")).json()
        assert body["result"] == "timeout"


@pytest.mark.asyncio
async def test_reload_settles_an_expired_question(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-reload")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(60)
        start = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        # Phase 283 D-07: the question that ran out is a timeout, and the next one waits for
        # Ready, since the trainer was away.
        assert start["outcome"] is None and start["prompt"] is None
        assert start["awaiting_ready"] is True
        assert [a["result"] for a in start["answered"]] == ["timeout"]
        # A second reload does not start a clock either.
        again = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert again["prompt"] is None and again["awaiting_ready"] is True
        ready = (await client.post(f"{BASE}/{session_id}/windows/0/begin")).json()
        assert ready["prompt"]["question_idx"] == 2 and ready["awaiting_ready"] is False
        assert ready["prompt"]["timer_remaining_ms"] == int((QUESTION_SECONDS + anim(2)) * 1000)
        # The last question running out ends the sequence, as any last answer does.
        clock.advance(60)
        over = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
        assert over["outcome"] == "timeout" and over["awaiting_ready"] is False
        assert [a["result"] for a in over["answered"]] == ["timeout", "timeout"]


@pytest.mark.asyncio
async def test_a_reload_after_a_wrong_answer_resumes_at_the_next_question(
    ctx: Ctx, clock: Clock
) -> None:
    """Phase 283 AC-7: the next question is on the clock, and a reload shows it."""
    user_id, token = await ctx.user("tc-reload-wrong")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_THREAT, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(2)
        assert (await answer(client, session_id, 1, "no_threat")).json()["result"] == "missed"
        clock.advance(anim(2) + 3)
        start = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
    assert start["outcome"] is None and start["prompt"]["question_idx"] == 2
    assert start["awaiting_ready"] is False
    assert [a["result"] for a in start["answered"]] == ["missed"]
    assert start["window_points"] == 0


@pytest.mark.asyncio
async def test_illegal_arrow_and_double_submit(ctx: Ctx, clock: Clock) -> None:
    user_id, token = await ctx.user("tc-illegal")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        assert (await answer(client, session_id, 1, "arrow", "a1a8")).status_code == 422
        assert (await answer(client, session_id, 1, "no_threat")).status_code == 200
        assert (await answer(client, session_id, 1, "no_threat")).status_code == 409


@pytest.mark.asyncio
async def test_other_users_session_is_not_found(ctx: Ctx) -> None:
    owner_id, _ = await ctx.user("tc-owner")
    _, intruder_token = await ctx.user("tc-intruder")
    session_id = await open_session(ctx, owner_id, [([20], [Q_NONE])])
    async with api_client(intruder_token) as client:
        assert (await client.post(f"{BASE}/{session_id}/windows/0/start")).status_code == 404


# ---------------------------------------------------------------------------
# AC-6: one session ahead
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_finish_prepares_exactly_one_further_session(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, token = await ctx.user("tc-ahead")
    # The size the patched plan below draws: a prepared session shorter than the trainer's size
    # is topped up by the next run.
    await set_train_settings(ctx.test_engine, user_id, threat_check_per_session=2)
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "new_rng", lambda: random.Random(1))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    session_id = await open_session(ctx, user_id, [([20], [Q_NONE])])
    own_windows = (ThreatCheckWindow.prepared_for_user_id == user_id,)
    before = await count(ctx.test_engine, ThreatCheckWindow, *own_windows)
    async with api_client(token) as client:
        await begin(client, session_id)
        await answer(client, session_id, 1, "no_threat")
        # A user who never finishes has nothing prepared.
        assert scheduled.preparations == []
        # The last move completes the session; the finish requests only read the result.
        await waste_better_move(client, session_id)
        assert scheduled.preparations == [user_id]
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
    assert scheduled.preparations == [user_id]
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows >= 2
    assert await count(ctx.test_engine, ThreatCheckWindow, *own_windows) == before + 2
    prepared = (ThreatCheckSession.user_id == user_id, ThreatCheckSession.status == "prepared")
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
    # A second run prepares nothing more.
    assert await prep.prepare_next_session(user_id) is None
    async with api_client(token) as client:
        # Phase 282 D-15: the day is done, so a second Start that day shows the finished session
        # and leaves the prepared one for the next session day.
        same_day = (await client.post(BASE)).json()
        assert same_day["session_id"] == session_id and same_day["completed"] is True
        assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 1
        clock.advance(_ONE_DAY_S)
        started = (await client.post(BASE)).json()
    assert started["session_id"] != session_id and started["completed"] is False
    assert started["window_count"] == 2
    assert await count(ctx.test_engine, ThreatCheckSession, *prepared) == 0


class _DeadEngineGrader:
    """Every search fails, as when no engine is running."""

    def __init__(self) -> None:
        self.searches = 0
        self.failed_searches = 0

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        self.failed_searches += 1
        return None


@pytest.mark.asyncio
async def test_failed_search_does_not_reject_the_anchor(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A search that returns nothing is no verdict: the candidate stays for a later run (D-36).
    user_id, _ = await ctx.user("tc-dead-engine")
    game_id = await ctx.game(user_id, blunder_ply=30)
    grader = _DeadEngineGrader()
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    rejected = (ThreatCheckAnchorRejection.game_id == game_id,)
    assert await count(ctx.test_engine, ThreatCheckAnchorRejection, *rejected) == 0


@pytest.mark.asyncio
async def test_unconfirmed_own_anchor_is_rejected_once(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    user_id, _ = await ctx.user("tc-reject")
    await ctx.game(user_id, blunder_ply=30)
    grader = StubGrader({})
    monkeypatch.setattr(prep, "new_grader", lambda: grader)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    await prep.prepare_next_session(user_id)
    assert grader.searches == 1
    grader.searches = 0
    await prep.prepare_next_session(user_id)
    assert grader.searches == 0


# ---------------------------------------------------------------------------
# AC-7: origin mix, first session, guests, pool refill
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("guest", [False, True])
async def test_first_session_comes_from_the_pool(ctx: Ctx, guest: bool) -> None:
    stranger_id, _ = await ctx.user("tc-stranger")
    pool_ids = set(await pool_windows(ctx, stranger_id, THREAT_CHECK_SESSION_WINDOWS))
    user_id, token = await ctx.user("tc-first", guest=guest)
    async with api_client(token) as client:
        response = await client.post(BASE)
    assert response.status_code == 200, response.text
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        served = (
            (
                await session.execute(
                    select(ThreatCheckSessionWindow).where(
                        ThreatCheckSessionWindow.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert served and all(not row.is_own for row in served)
    # Leaked pool rows of other tests may join the draw, so membership is not asserted.
    assert len(served) <= THREAT_CHECK_SESSION_WINDOWS
    assert pool_ids


@pytest.mark.asyncio
async def test_origin_mix_own_and_pool(ctx: Ctx) -> None:
    stranger_id, _ = await ctx.user("tc-stranger2")
    user_id, _ = await ctx.user("tc-mix")
    await pool_windows(ctx, stranger_id, 4, elo=2590)
    own_game = await ctx.game(user_id)
    own_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=own_game, question_plies=[20], questions=[Q_THREAT], prepared_for=user_id
            )
        ],
    )
    plan = [
        SlotPlan("own", "anchored"),
        SlotPlan("foreign", "anchored"),
        SlotPlan("own", "anchored"),  # no own supply left: served from the pool
    ]
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=2590)
    assert [is_own for _, is_own in picked] == [True, False, False]
    assert picked[0][0].window_id == own_ids[0]


@pytest.mark.asyncio
async def test_foreign_slot_without_pool_supply_takes_an_own_window(ctx: Ctx) -> None:
    # D-64. UAT: a thin band gave a session of one window, though own windows could fill it.
    user_id, _ = await ctx.user("tc-thin-band")
    own_game = await ctx.game(user_id)
    own_ids = await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=own_game,
                question_plies=[20 + 2 * i],
                questions=[Q_THREAT],
                prepared_for=user_id,
            )
            for i in range(2)
        ],
    )
    plan = [SlotPlan("foreign", "anchored"), SlotPlan("own", "anchored")]
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        # A band no test seeds a pool window in.
        picked = await prep.compose_windows(session, user_id=user_id, plan=plan, level=3400)
    assert [(w.window_id, is_own) for w, is_own in picked] == [(i, True) for i in own_ids]


@pytest.mark.asyncio
async def test_preparation_builds_own_windows_for_slots_the_pool_cannot_fill(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # D-64: two foreign slots and an empty band, so both windows come from the trainer's games.
    user_id, token = await ctx.user("tc-own-fill")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(user_id, blunder_ply=anchor, rating=3400)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(
        prep, "draw_slot_plan", lambda rng, size: [SlotPlan("foreign", "anchored")] * 2
    )
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows == 2
    async with api_client(token) as client:
        started = (await client.post(BASE)).json()
    assert started["window_count"] == 2


async def _own_blunder_games(ctx: Ctx, user_id: int, games: int, anchor: int) -> None:
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(games):
        game_id = await ctx.game(user_id, blunder_ply=anchor)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)


@pytest.mark.asyncio
async def test_preparation_draws_further_batches_until_the_own_slots_are_filled(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Bug fix 2026-12-20: one batch of candidates was all a preparation drew, so a batch that
    # could not fill the own slots left them to the pool. A batch of one candidate stands for a
    # batch that builds too little.
    user_id, _ = await ctx.user("tc-batches")
    anchor = 30
    await _own_blunder_games(ctx, user_id, 3, anchor)
    monkeypatch.setattr(prep, "_CANDIDATES_PER_BATCH", 1)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: SEED_UCIS[anchor + 1]}))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows == 2
    own = (ThreatCheckSessionWindow.user_id == user_id, ThreatCheckSessionWindow.is_own)
    assert await count(ctx.test_engine, ThreatCheckSessionWindow, *own) == 2


@pytest.mark.asyncio
async def test_batches_draw_no_candidate_twice_and_stop_at_their_limit(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # No anchor confirms. Two candidates: each is searched once, then the draw is empty. More
    # candidates than batches: the run stops at MAX_OWN_PREP_BATCHES.
    monkeypatch.setattr(prep, "_CANDIDATES_PER_BATCH", 1)
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    for prefix, games, searches in (
        ("tc-batch-few", 2, 2),
        ("tc-batch-many", MAX_OWN_PREP_BATCHES + 2, MAX_OWN_PREP_BATCHES),
    ):
        user_id, _ = await ctx.user(prefix)
        await _own_blunder_games(ctx, user_id, games, 30)
        grader = StubGrader({})
        monkeypatch.setattr(prep, "new_grader", lambda grader=grader: grader)
        await prep.prepare_next_session(user_id)
        assert grader.searches == searches


@pytest.mark.asyncio
async def test_an_earlier_own_flaw_does_not_stop_the_window(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Rule change 2026-12-20: the lead questions used to stop at an earlier flaw of the responder,
    # so a mistake one move before the blunder left one lead question and dropped the anchor.
    user_id, _ = await ctx.user("tc-earlier-flaw")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    game_id = await ctx.game(user_id, blunder_ply=anchor)
    await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        blunder = (
            await session.execute(
                select(GameFlaw).where(GameFlaw.game_id == game_id, GameFlaw.ply == anchor)
            )
        ).scalar_one()
        session.add(
            GameFlaw(
                user_id=user_id,
                game_id=game_id,
                ply=anchor - 4,
                severity=_MISTAKE_SEVERITY,
                phase=blunder.phase,
                is_miss=False,
                is_lucky=False,
                is_reversed=False,
                is_squandered=False,
                fen=blunder.fen,
            )
        )
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")])
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows == 1
    async with maker() as session:
        window = (
            await session.execute(
                select(ThreatCheckWindow).where(ThreatCheckWindow.game_id == game_id)
            )
        ).scalar_one()
    # The window runs past the mistake: its first question lies before it.
    assert window.anchor_ply == anchor
    assert window.question_count >= WINDOW_MIN_QUESTIONS
    assert window.first_ply < anchor - 4


@pytest.mark.asyncio
async def test_windows_of_one_game_share_no_position(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Review fix 2026-12-20: without the flaw stop, a window could walk back over the window of
    # an earlier blunder, and a blunder inside a stored window could end a window of its own.
    user_id, _ = await ctx.user("tc-no-overlap")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    game_id = await ctx.game(user_id, blunder_ply=anchor)
    await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    stored_last = anchor - 6
    await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id,
                question_plies=[stored_last - 4, stored_last - 2, stored_last],
                questions=[Q_NONE] * 3,
                prepared_for=user_id,
            )
        ],
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session, session.begin():
        blunder = (
            await session.execute(
                select(GameFlaw).where(GameFlaw.game_id == game_id, GameFlaw.ply == anchor)
            )
        ).scalar_one()
        # A second blunder, on a question of the stored window.
        session.add(
            GameFlaw(
                user_id=user_id,
                game_id=game_id,
                ply=stored_last - 2,
                severity=blunder.severity,
                material_loss=blunder.material_loss,
                material_missed=blunder.material_missed,
                phase=blunder.phase,
                is_miss=False,
                is_lucky=False,
                is_reversed=False,
                is_squandered=False,
                fen=blunder.fen,
            )
        )
    async with maker() as session:
        drawn = await repo.own_anchor_candidates(session, user_id=user_id, limit=10)
    assert [(row.game_id, row.ply) for row in drawn] == [(game_id, anchor)]
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "draw_question_count", lambda rng: 6)
    # Two slots: the stored window fills one from the stock, the other one is built.
    monkeypatch.setattr(prep, "draw_slot_plan", lambda rng, size: [SlotPlan("own", "anchored")] * 2)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    stats = await prep.prepare_next_session(user_id)
    assert stats is not None and stats.windows == 1
    async with maker() as session:
        window = (
            await session.execute(
                select(ThreatCheckWindow).where(
                    ThreatCheckWindow.game_id == game_id, ThreatCheckWindow.anchor_ply == anchor
                )
            )
        ).scalar_one()
    # Six questions were asked for; there is room for two before the anchor.
    assert window.first_ply == stored_last + 1
    assert window.question_count == 3


@pytest.mark.asyncio
async def test_no_window_is_served_twice_and_a_short_supply_is_prepared(
    ctx: Ctx, clock: Clock, scheduled: Scheduled, monkeypatch: pytest.MonkeyPatch
) -> None:
    stranger_id, _ = await ctx.user("tc-stranger3")
    user_id, token = await ctx.user("tc-twice")
    await pool_windows(ctx, stranger_id, 1, elo=2600)
    monkeypatch.setattr(prep, "refill_pool", no_refill)
    async with api_client(token) as client:
        # D-64: one pool window is short of a session, so nothing is served as it stands; the
        # preparation (no own games here, so the pool window alone) leaves a prepared session.
        assert (await client.post(BASE)).status_code == 409
        assert scheduled.preparations == [user_id]
        await prep.prepare_next_session(user_id)
        first = (await client.post(BASE)).json()
        assert first["window_count"] == 1
        session_id = first["session_id"]
        for position in range(first["window_count"]):
            begun = await begin(client, session_id, position)
            await answer(
                client, session_id, begun["prompt"]["question_idx"], "timeout", position=position
            )
            await waste_better_move(client, session_id, position)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200
        # The only pool window was served: the next day's start finds nothing and prepares again.
        clock.advance(_ONE_DAY_S)
        assert (await client.post(BASE)).status_code == 409
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        served = (
            (
                await session.execute(
                    select(ThreatCheckSessionWindow.window_id).where(
                        ThreatCheckSessionWindow.user_id == user_id
                    )
                )
            )
            .scalars()
            .all()
        )
    assert len(served) == len(set(served)) == first["window_count"]
    # The short first start, the finish (D-13) and the empty second start.
    assert scheduled.preparations == [user_id] * 3
    assert scheduled.refills == []


@pytest.mark.asyncio
async def test_pool_refill_builds_foreign_windows_in_the_band(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch
) -> None:
    stranger_id, _ = await ctx.user("tc-stranger4")
    user_id, _ = await ctx.user("tc-refill")
    anchor = 30
    refutation = SEED_UCIS[anchor + 1]
    for _ in range(3):
        game_id = await ctx.game(stranger_id, blunder_ply=anchor, rating=2600)
        await set_refutation_pv(ctx.test_engine, game_id=game_id, ply=anchor + 1, pv=refutation)
    monkeypatch.setattr(prep, "new_grader", lambda: StubGrader({anchor: refutation}))
    monkeypatch.setattr(prep, "POOL_SAMPLE_PERCENTS", (100.0,))
    stats = prep.PrepStats()
    await prep.refill_pool(user_id=user_id, level=2600, need={"anchored": 2}, stats=stats)
    assert stats.by_kind["anchored"] >= 2
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        in_band = await repo.count_pool_in_band(
            session, user_id=user_id, level=2600, band=150, kind="anchored"
        )
    assert in_band >= 2


# ---------------------------------------------------------------------------
# D-68: the analysis board's threat arrows (SEED-261208-r4k), AC-15
# ---------------------------------------------------------------------------

_THREATS = "/api/threat-check/position-threats"
# White to move, Black's rook hits the undefended knight on d4 (see test_threat_overlay.py).
_HANGING_KNIGHT = "3r2k1/5ppp/8/8/3N4/7P/5PP1/6K1 w - - 0 1"


async def _flat_search(board: chess.Board, multipv: int, *, deep: bool = False) -> Sequence[PvLine]:
    return [PvLine(cp=0, mate=None, pv=(m.uci(),)) for m in list(board.legal_moves)[:multipv]]


async def _no_search(board: chess.Board, multipv: int, *, deep: bool = False) -> None:
    return None


@pytest.fixture
def overlay_cache() -> Iterator[None]:
    threat_overlay.clear_cache()
    yield
    threat_overlay.clear_cache()


@pytest.mark.asyncio
async def test_position_threats_is_admin_only(ctx: Ctx) -> None:
    """Phase 282 D-50: the beta flag alone no longer opens it."""
    _, token = await ctx.user("tc-ov-beta", beta=True)
    async with api_client(token) as client:
        response = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_position_threats_draws_the_hanging_piece(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    monkeypatch.setattr(threat_search, "interactive_search", _flat_search)
    _, token = await ctx.user("tc-ov", beta=False, admin=True)
    async with api_client(token) as client:
        response = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert response.status_code == 200
    body = response.json()
    assert body["fen"] == _HANGING_KNIGHT
    assert body["threats"] == ["d8d4"]
    assert body["smaller"] == []


@pytest.mark.asyncio
async def test_position_threats_gives_its_connection_back_before_the_engine_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    order: list[str] = []

    class _Session:
        async def commit(self) -> None:
            order.append("commit")

    async def no_live_question(*_: Any, **__: Any) -> bool:
        order.append("read")
        return False

    async def grade(_: chess.Board) -> threat_overlay.PositionThreats:
        order.append("engine")
        return threat_overlay.PositionThreats()

    monkeypatch.setattr(threat_check_router.service, "has_live_question", no_live_question)
    monkeypatch.setattr(threat_overlay, "position_threats", grade)
    await threat_check_router.position_threats(
        fen=_HANGING_KNIGHT,
        user=cast(User, SimpleNamespace(id=1)),
        session=cast(AsyncSession, _Session()),
        now_utc=datetime.datetime.now(datetime.timezone.utc),
    )
    assert order == ["read", "commit", "engine"]


@pytest.mark.asyncio
async def test_position_threats_refuses_a_bad_fen_and_reports_engine_failure(
    ctx: Ctx, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    monkeypatch.setattr(threat_search, "interactive_search", _no_search)
    _, token = await ctx.user("tc-ov-bad", admin=True)
    async with api_client(token) as client:
        junk = await client.get(_THREATS, params={"fen": "not a fen"})
        # Two white kings: parses, but is no legal position.
        invalid = await client.get(_THREATS, params={"fen": "6k1/8/8/8/8/8/8/K5K1 w - - 0 1"})
        failed = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert junk.status_code == 422
    assert invalid.status_code == 422
    assert failed.status_code == 503


# ---------------------------------------------------------------------------
# Review fixes at the phase close (2026-12-11): races, the lapsed prompt, AC-9 by inference
# ---------------------------------------------------------------------------

_DAY_S = 86_400.0
_INT4_MAX_DAYS = 26  # 2**31 ms is 24.9 days


@pytest.mark.asyncio
async def test_question_left_open_for_weeks_settles_as_a_timeout(ctx: Ctx, clock: Clock) -> None:
    """The elapsed time overflowed its int4 column: the window could never be read again and the
    session never finished."""
    user_id, token = await ctx.user("tc-lapsed")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        clock.advance(_INT4_MAX_DAYS * _DAY_S)
        reload = await client.post(f"{BASE}/{session_id}/windows/0/start")
        assert reload.status_code == 200, reload.text
        assert [a["result"] for a in reload.json()["answered"]] == ["timeout"]
        # Phase 283: the sequence goes on; its last question runs out the same way.
        await client.post(f"{BASE}/{session_id}/windows/0/begin")
        clock.advance(_INT4_MAX_DAYS * _DAY_S)
        reload = await client.post(f"{BASE}/{session_id}/windows/0/start")
        assert reload.status_code == 200, reload.text
        assert reload.json()["outcome"] == "timeout"
        await waste_better_move(client, session_id)
        assert (await client.post(f"{BASE}/{session_id}/finish")).status_code == 200


@pytest.mark.asyncio
async def test_concurrent_starts_open_one_session(ctx: Ctx, clock: Clock) -> None:
    """Three starts at once gave one session, one unique-index error and one false "no supply"."""
    stranger_id, _ = await ctx.user("tc-race-stranger")
    await pool_windows(ctx, stranger_id, THREAT_CHECK_SESSION_WINDOWS + 2)
    user_id, token = await ctx.user("tc-race-start")
    async with api_client(token) as client:
        responses = await asyncio.gather(*[client.post(BASE) for _ in range(3)])
    assert [r.status_code for r in responses] == [200, 200, 200]
    assert len({r.json()["session_id"] for r in responses}) == 1
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        count = await session.scalar(
            select(func.count())
            .select_from(ThreatCheckSession)
            .where(ThreatCheckSession.user_id == user_id)
        )
    assert count == 1


@pytest.mark.asyncio
async def test_concurrent_ready_issues_one_prompt(ctx: Ctx, clock: Clock) -> None:
    """A double click on Ready inserted the first prompt twice (a primary-key error)."""
    user_id, token = await ctx.user("tc-race-ready")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        start = await client.post(f"{BASE}/{session_id}/windows/0/start")
        assert start.status_code == 200
        begins = await asyncio.gather(
            *[client.post(f"{BASE}/{session_id}/windows/0/begin") for _ in range(4)]
        )
    assert [r.status_code for r in begins] == [200] * 4
    assert {r.json()["prompt"]["question_idx"] for r in begins} == {1}


class _SlowOwnLineSearch:
    """`search_arrow_line` that takes real time, as the engine does."""

    def __init__(self, delay_s: float, kind: LineKind | None) -> None:
        self.delay_s = delay_s
        self.kind: LineKind | None = kind

    async def __call__(
        self, board: chess.Board, es_before: float, arrow_uci: str
    ) -> GradedLine | None:
        await asyncio.sleep(self.delay_s)
        if self.kind is None:
            return None
        return GradedLine(
            move=arrow_uci,
            pv=(arrow_uci,),
            es_after=es_before - 0.2,
            gain=0.2,
            material=3,
            mate_ply=None,
            win_depth=3,
            kind=self.kind,
        )


_ONE_DAY_S = 24 * 60 * 60
_SEARCH_DELAY_S = 0.6
_SECOND_ANSWER_AFTER_S = 0.2


@pytest.mark.asyncio
async def test_second_answer_cannot_overtake_an_arrow_being_searched(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """An arrow outside the lines is searched before its grade is written. "No threat" sent during
    that search was graded in its place, so a slow response allowed a second try."""
    monkeypatch.setattr(
        threat_check_service, "search_arrow_line", _SlowOwnLineSearch(_SEARCH_DELAY_S, "quiet")
    )
    user_id, token = await ctx.user("tc-race-overtake")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_THREAT])])
    async with api_client(token) as client:
        await begin(client, session_id)
        first_task = asyncio.create_task(answer(client, session_id, 1, "arrow", null_moves(20)[-1]))
        await asyncio.sleep(_SECOND_ANSWER_AFTER_S)
        second = await answer(client, session_id, 1, "no_threat")
        first = await first_task
    assert first.status_code == 200 and first.json()["result"] == "false_alarm"
    assert second.status_code == 409


@pytest.mark.asyncio
async def test_next_question_clock_starts_after_the_arrow_search(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The next prompt was dated at the request's arrival, so the search of an accepted arrow came
    out of the player's time for the following question."""
    monkeypatch.setattr(
        threat_check_service, "search_arrow_line", _SlowOwnLineSearch(_SEARCH_DELAY_S, "near")
    )
    user_id, token = await ctx.user("tc-clock-search")
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        body = (await answer(client, session_id, 1, "arrow", null_moves(20)[-1])).json()
        assert body["result"] == "accepted_unclear"
        # The test clock stands still, so a reload reads the prompt's date directly.
        reload = (await client.post(f"{BASE}/{session_id}/windows/0/start")).json()
    full_ms = int((QUESTION_SECONDS + anim(2)) * 1000) + FEEDBACK_HOLD_MS
    searched_ms = int(_SEARCH_DELAY_S * 1000)
    assert reload["prompt"]["timer_remaining_ms"] >= full_ms + searched_ms - 50


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("verdict", "kind"),
    [
        (Q_THREAT, "arrow"),
        (Q_NONE, "no_threat"),
        # Phase 283 AC-6: the next question follows a wrong answer too.
        (Q_NONE, "arrow"),
        (Q_THREAT, "no_threat"),
        (Q_NONE, "timeout"),
    ],
)
async def test_every_answer_is_given_its_feedback_hold_before_the_next_clock(
    ctx: Ctx, clock: Clock, verdict: SeedQuestion, kind: str
) -> None:
    """Phase 283 D-19: the client holds every answer's feedback (grade, points badge, a drawn
    arrow) before it plays on, and that time is the server's, not the player's. Until then only
    a drawn arrow was held (282 D-39) and "No threat" or a timeout played on at once."""
    user_id, token = await ctx.user(f"tc-hold-{kind}-{verdict.verdict}")
    session_id = await open_session(ctx, user_id, [([20, 22], [verdict, Q_NONE])])
    async with api_client(token) as client:
        await begin(client, session_id)
        arrow = null_moves(20)[0] if kind == "arrow" else None
        body = (await answer(client, session_id, 1, kind, arrow)).json()
    full_ms = int((QUESTION_SECONDS + anim(2)) * 1000)
    assert body["next_prompt"]["timer_remaining_ms"] == full_ms + FEEDBACK_HOLD_MS


@pytest.mark.asyncio
async def test_possible_points_and_length_stay_hidden_until_a_window_ends(
    ctx: Ctx, clock: Clock
) -> None:
    """AC-9 by inference: (possible points - questions) / 2 is the number of threat questions."""
    user_id, token = await ctx.user("tc-leak")
    session_id = await open_session(
        ctx,
        user_id,
        [([20, 22], [Q_NONE, Q_THREAT]), ([30, 32, 34], [Q_THREAT, Q_NONE, Q_THREAT])],
    )
    async with api_client(token) as client:
        before = (await client.get(f"{BASE}/open")).json()
        assert [w["points_possible"] for w in before["windows"]] == [None, None]
        begun = await begin(client, session_id)
        assert "question_count" not in keys(begun)
        wrong = (await answer(client, session_id, 1, "arrow", null_moves(20)[-1])).json()
        assert wrong["result"] == "false_alarm" and not wrong["window_ended"]
        # Phase 283: the window goes on after a wrong answer, so its points stay hidden.
        during = (await client.get(f"{BASE}/open")).json()
        assert [w["points_possible"] for w in during["windows"]] == [None, None]
        clock.advance(anim(2) + 2)
        ended = (await answer(client, session_id, 2, "no_threat")).json()
        assert ended["window_ended"]
        await waste_better_move(client, session_id)
        after = (await client.get(f"{BASE}/open")).json()
    assert [w["points_possible"] for w in after["windows"]] == [
        NO_THREAT_POINTS + THREAT_POINTS + BETTER_MOVE_POINTS,
        None,
    ]


@pytest.mark.asyncio
async def test_position_threats_is_refused_while_a_question_is_on_the_clock(
    ctx: Ctx, clock: Clock, monkeypatch: pytest.MonkeyPatch, overlay_cache: None
) -> None:
    """AC-9: the overlay runs the drill's grader, so it answered the open question's key."""
    monkeypatch.setattr(threat_search, "interactive_search", _flat_search)
    user_id, token = await ctx.user("tc-oracle", admin=True)
    session_id = await open_session(ctx, user_id, [([20, 22], [Q_NONE, Q_NONE])])
    async with api_client(token) as client:
        gate = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
        await begin(client, session_id)
        live = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
        clock.advance(anim(2) + QUESTION_SECONDS + ANSWER_GRACE_MS / 1000 + 1)
        lapsed = await client.get(_THREATS, params={"fen": _HANGING_KNIGHT})
    assert gate.status_code == 200
    assert live.status_code == 409
    assert lapsed.status_code == 200


@pytest.mark.asyncio
async def test_own_window_of_a_deleted_game_is_not_served(ctx: Ctx) -> None:
    user_id, _ = await ctx.user("tc-gone-game")
    game_id = await ctx.game(user_id)
    await insert_windows(
        ctx.test_engine,
        [
            new_window(
                game_id=game_id, question_plies=[20], questions=[Q_THREAT], prepared_for=user_id
            )
        ],
    )
    maker = async_sessionmaker(ctx.test_engine, expire_on_commit=False)
    async with maker() as session:
        assert len(await repo.own_prepared_windows(session, user_id=user_id)) == 1
    await delete_games(ctx.test_engine, [game_id])
    async with maker() as session:
        assert await repo.own_prepared_windows(session, user_id=user_id) == []
