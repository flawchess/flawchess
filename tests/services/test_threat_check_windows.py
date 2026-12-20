"""Window builder of the Threat Check drill (Phase 273, AC-4 and AC-5).

The verdicts are stubbed (AC-5) or come from the real classification core on a stubbed engine
that counts searches (AC-4); no Stockfish runs here.
"""

from __future__ import annotations

import random
from collections import Counter
from collections.abc import Mapping, Sequence

import chess
import pytest

from app.services.engine import PvLine
from app.services.threat_check_rules import (
    MAX_PLAYED_THROUGH_MOVES,
    MIN_QUESTION_PLY,
    OWN_ORIGIN_SHARE,
    WINDOW_MAX_QUESTIONS,
    WINDOW_MIN_QUESTIONS,
)
from app.services import threat_check_windows as windows
from app.services.threat_check_windows import (
    AnchorCandidate,
    EngineGrader,
    GameStretch,
    build_anchored_window,
    draw_question_count,
    draw_slot_plan,
    null_replay_passes,
    order_anchor_candidates,
)
from app.services.threat_grader import ThreatVerdict, Verdict
from app.services.threat_search import GradedQuestion

_GAME_PLIES = 80
_ES = 0.5
_KEY = "a1a2"


def _quiet_game(seed: int = 7, plies: int = _GAME_PLIES) -> tuple[str, ...]:
    """A seeded legal game whose moves give no check, so every position is askable."""
    rng = random.Random(seed)
    board = chess.Board()
    moves: list[str] = []
    while len(moves) < plies:
        legal = [m for m in board.legal_moves if not board.gives_check(m)]
        if not legal:
            break
        move = rng.choice(sorted(legal, key=lambda m: m.uci()))
        board.push(move)
        moves.append(move.uci())
    assert len(moves) == plies
    return tuple(moves)


_MOVES = _quiet_game()


def _stretch(
    *,
    es: Mapping[int, float] | None = None,
    moves: tuple[str, ...] = _MOVES,
) -> GameStretch:
    """White responds; every white ply carries a stored in-band ES unless `es` says otherwise."""
    stored = {ply: _ES for ply in range(0, len(moves), 2)} if es is None else es
    return GameStretch(game_id=1, moves=moves, responder_is_white=True, es_before=stored)


class StubGrader:
    """Verdict per ply (default none); counts one search per graded position."""

    def __init__(
        self, verdicts: Mapping[int, Verdict] | None = None, ungraded: frozenset[int] = frozenset()
    ) -> None:
        self.verdicts = dict(verdicts or {})
        # Plies the grader asks no question at (the node cap, an ES outside the band).
        self.ungraded = ungraded
        self.searches = 0
        self.failed_searches = 0
        self.graded_plies: list[int] = []

    async def grade(self, board: chess.Board, es_before: float | None) -> GradedQuestion | None:
        self.searches += 1
        ply = len(board.move_stack)
        self.graded_plies.append(ply)
        if ply in self.ungraded:
            return None
        verdict = self.verdicts.get(ply, "none")
        moves = (_KEY,) if verdict != "none" else ()
        return GradedQuestion(
            es_before=_ES if es_before is None else es_before,
            verdict=ThreatVerdict(verdict=verdict, moves=moves, lines=()),
        )


def _candidate(ply: int, refutation: str = _KEY) -> AnchorCandidate:
    return AnchorCandidate(
        game_id=1, ply=ply, material_loss=3.0, refutation_pv=refutation, passes_null_replay=True
    )


# ---------------------------------------------------------------------------
# AC-5: anchored windows
# ---------------------------------------------------------------------------

_ANCHOR = 40


@pytest.mark.asyncio
@pytest.mark.parametrize("count", range(WINDOW_MIN_QUESTIONS, WINDOW_MAX_QUESTIONS + 1))
async def test_anchored_window_ends_at_the_anchor(count: int) -> None:
    grader = StubGrader({_ANCHOR: "threat"})
    window = await build_anchored_window(_stretch(), _candidate(_ANCHOR), count, grader)
    assert window is not None
    plies = [q.ply for q in window.questions]
    assert len(plies) == count
    assert plies[-1] == _ANCHOR
    assert window.anchor_ply == _ANCHOR
    assert plies == list(range(_ANCHOR - 2 * (count - 1), _ANCHOR + 1, 2))
    # The snapshot starts on the opponent move before the first question and ends on the blunder.
    assert window.first_ply == plies[0] - 1
    assert window.move_ucis == _MOVES[plies[0] - 1 : _ANCHOR + 1]
    assert window.start_fen == _stretch().board_before(plies[0] - 1).fen()
    assert window.prior_uci == _MOVES[plies[0] - 2]
    # A verdict is stored for every question.
    assert all(q.graded.verdict is not None for q in window.questions)
    assert window.searches == count


@pytest.mark.asyncio
async def test_stretch_below_the_minimum_drops_the_anchor_without_a_search() -> None:
    # D-39 (UAT): a window is never served shorter than WINDOW_MIN_QUESTIONS. One askable position
    # between the floor and the anchor is one question short.
    anchor = MIN_QUESTION_PLY + 2
    grader = StubGrader({anchor: "threat"})
    assert await build_anchored_window(_stretch(), _candidate(anchor), 5, grader) is None
    assert grader.searches == 0


@pytest.mark.asyncio
async def test_lead_stops_at_the_ply_floor() -> None:
    anchor = MIN_QUESTION_PLY + 4
    window = await build_anchored_window(
        _stretch(), _candidate(anchor), 5, StubGrader({anchor: "threat"})
    )
    assert window is not None
    assert [q.ply for q in window.questions] == [MIN_QUESTION_PLY, MIN_QUESTION_PLY + 2, anchor]


@pytest.mark.asyncio
async def test_out_of_band_position_plays_through_without_a_search() -> None:
    es = {ply: _ES for ply in range(0, _GAME_PLIES, 2)}
    es[_ANCHOR - 2] = 0.95
    grader = StubGrader({_ANCHOR: "threat"})
    window = await build_anchored_window(_stretch(es=es), _candidate(_ANCHOR), 3, grader)
    assert window is not None
    assert [q.ply for q in window.questions] == [_ANCHOR - 6, _ANCHOR - 4, _ANCHOR]
    assert _ANCHOR - 2 not in grader.graded_plies
    # The played-through position stays in the move snapshot.
    assert window.move_ucis == _MOVES[_ANCHOR - 7 : _ANCHOR + 1]


@pytest.mark.asyncio
async def test_lead_stops_at_a_long_run_of_played_through_moves() -> None:
    # A run of MAX_PLAYED_THROUGH_MOVES is played through; one more ends the lead walk there, so
    # the window never replays a long decided stretch between two questions.
    grader = StubGrader({_ANCHOR: "threat"})
    es = {ply: _ES for ply in range(0, _GAME_PLIES, 2)}
    run = [_ANCHOR - 4 - 2 * n for n in range(MAX_PLAYED_THROUGH_MOVES + 1)]
    for ply in run[:-1]:
        es[ply] = 0.95
    window = await build_anchored_window(_stretch(es=es), _candidate(_ANCHOR), 3, grader)
    assert window is not None
    assert [q.ply for q in window.questions] == [run[-1], _ANCHOR - 2, _ANCHOR]
    es[run[-1]] = 0.95
    grader = StubGrader({_ANCHOR: "threat"})
    assert await build_anchored_window(_stretch(es=es), _candidate(_ANCHOR), 3, grader) is None
    assert grader.searches == 0


@pytest.mark.asyncio
async def test_lead_ends_above_a_stored_window_of_the_game() -> None:
    # Review fix: two windows of one game could ask the same positions. A window stored for the
    # same audience ends at `after_ply`; the questions of a new one start above it.
    grader = StubGrader({_ANCHOR: "threat"})
    window = await build_anchored_window(_stretch(), _candidate(_ANCHOR), 5, grader, _ANCHOR - 6)
    assert window is not None
    assert [q.ply for q in window.questions] == [_ANCHOR - 4, _ANCHOR - 2, _ANCHOR]
    # Too little room above the stored window: dropped before any search.
    grader = StubGrader({_ANCHOR: "threat"})
    assert (
        await build_anchored_window(_stretch(), _candidate(_ANCHOR), 5, grader, _ANCHOR - 4) is None
    )
    assert grader.searches == 0


@pytest.mark.asyncio
async def test_ungraded_lead_plies_count_as_played_through() -> None:
    # Review fix: a lead ply without a question was dropped and the walk went on, so the run of
    # moves played through had no limit once the grader was involved.
    run = [_ANCHOR - 4 - 2 * n for n in range(MAX_PLAYED_THROUGH_MOVES + 1)]
    grader = StubGrader({_ANCHOR: "threat"}, ungraded=frozenset(run[:-1]))
    window = await build_anchored_window(_stretch(), _candidate(_ANCHOR), 3, grader)
    assert window is not None
    assert [q.ply for q in window.questions] == [run[-1], _ANCHOR - 2, _ANCHOR]
    # One more ungraded ply: the walk stops there and searches nothing behind it.
    grader = StubGrader({_ANCHOR: "threat"}, ungraded=frozenset(run))
    assert await build_anchored_window(_stretch(), _candidate(_ANCHOR), 3, grader) is None
    assert min(grader.graded_plies) == run[-1]


@pytest.mark.asyncio
async def test_in_check_position_plays_through(monkeypatch: pytest.MonkeyPatch) -> None:
    # The floor is lowered so a short game reaches the check.
    monkeypatch.setattr("app.services.threat_check_windows.MIN_QUESTION_PLY", 0)
    # 1. e4 e5 2. Qh5 Nc6 3. Qxf7+: black, the responder, is in check at ply 5.
    moves = ("e2e4", "e7e5", "d1h5", "b8c6", "h5f7")
    board = chess.Board()
    for uci in moves:
        board.push_uci(uci)
    assert board.is_check()
    stretch = GameStretch(
        game_id=1,
        moves=(*moves, "e8f7", "b1c3", "d7d6", "a2a3"),
        responder_is_white=False,
        es_before={5: _ES, 7: _ES},
    )
    # Known before any search (D-18): no question at ply 5, one at ply 7.
    assert windows._skip_without_search(stretch, stretch.board_before(5), 5)
    assert not windows._skip_without_search(stretch, stretch.board_before(7), 7)


# ---------------------------------------------------------------------------
# AC-4: a candidate that does not confirm costs one search and builds nothing
# ---------------------------------------------------------------------------


def _counting_search(lines_for_null: Sequence[PvLine]):  # noqa: ANN202 - test stub
    calls: list[int] = []

    async def search(
        board: chess.Board, multipv: int, *, deep: bool = False
    ) -> Sequence[PvLine] | None:
        calls.append(multipv)
        if multipv == 1:
            return [PvLine(cp=0, mate=None, pv=("a2a3",))]
        return list(lines_for_null)

    return search, calls


@pytest.mark.asyncio
async def test_unconfirmed_anchor_costs_one_search() -> None:
    # The null-move lines cost nothing: verdict none, the anchor is dropped after its one search.
    search, calls = _counting_search([PvLine(cp=0, mate=None, pv=("b8c6",))])
    grader = EngineGrader(search=search)
    stretch = _stretch(moves=_MOVES)
    window = await build_anchored_window(stretch, _candidate(_ANCHOR, "b8c6"), 5, grader)
    assert window is None
    assert grader.searches == 1
    assert calls == [4]


@pytest.mark.asyncio
async def test_unconfirmed_anchor_without_stored_eval_costs_two_searches() -> None:
    search, calls = _counting_search([PvLine(cp=0, mate=None, pv=("b8c6",))])
    grader = EngineGrader(search=search)
    window = await build_anchored_window(_stretch(es={}), _candidate(_ANCHOR, "b8c6"), 5, grader)
    assert window is None
    assert calls == [1, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize("verdict", ["none", "unclear"])
async def test_anchor_without_threat_is_dropped(verdict: Verdict) -> None:
    grader = StubGrader({_ANCHOR: verdict})
    assert await build_anchored_window(_stretch(), _candidate(_ANCHOR), 6, grader) is None
    assert grader.searches == 1


@pytest.mark.asyncio
async def test_threat_not_executed_by_the_game_reply_is_dropped() -> None:
    grader = StubGrader({_ANCHOR: "threat"})
    candidate = _candidate(_ANCHOR, refutation="h7h6")
    assert await build_anchored_window(_stretch(), candidate, 6, grader) is None
    assert grader.searches == 1


@pytest.mark.asyncio
async def test_out_of_band_anchor_costs_nothing() -> None:
    es = {ply: _ES for ply in range(0, _GAME_PLIES, 2)}
    es[_ANCHOR] = 0.05
    grader = StubGrader({_ANCHOR: "threat"})
    assert await build_anchored_window(_stretch(es=es), _candidate(_ANCHOR), 6, grader) is None
    assert grader.searches == 0


# ---------------------------------------------------------------------------
# Draws and ordering
# ---------------------------------------------------------------------------


def test_slot_plan_draws_anchored_windows_at_the_own_share() -> None:
    rng = random.Random(273)
    slots = [slot for _ in range(4000) for slot in draw_slot_plan(rng, size=1)]
    origins = Counter(slot.origin for slot in slots)
    # D-58: no threat-free windows.
    assert {slot.kind for slot in slots} == {"anchored"}
    assert origins["own"] / len(slots) == pytest.approx(OWN_ORIGIN_SHARE, abs=0.03)


def test_slot_plan_is_seeded() -> None:
    assert draw_slot_plan(random.Random(5)) == draw_slot_plan(random.Random(5))


def test_question_counts_stay_in_range() -> None:
    rng = random.Random(1)
    drawn = {draw_question_count(rng) for _ in range(500)}
    assert drawn == set(range(WINDOW_MIN_QUESTIONS, WINDOW_MAX_QUESTIONS + 1))


def test_anchor_order_puts_null_replay_passers_first() -> None:
    def cand(ply: int, loss: float, passes: bool) -> AnchorCandidate:
        return AnchorCandidate(
            game_id=1, ply=ply, material_loss=loss, refutation_pv=None, passes_null_replay=passes
        )

    ordered = order_anchor_candidates(
        [cand(20, 9.0, False), cand(22, 1.0, True), cand(24, 2.5, False), cand(26, 0.5, True)],
        random.Random(0),
    )
    assert {c.ply for c in ordered[:2]} == {22, 26}
    assert [c.ply for c in ordered[2:]] == [20, 24]


def test_null_replay_passes_for_a_standing_threat() -> None:
    # White to move. If white passes, ...Nc2+ forks king and rook.
    board = chess.Board("r3k2r/8/8/8/1n6/8/8/R3K2R w KQkq - 0 1")
    assert null_replay_passes(board, "b4c2 e1d1 c2a1")
    # A check that wins nothing, and a missing refutation.
    assert not null_replay_passes(board, "b4d3 e1d1")
    assert not null_replay_passes(board, None)
