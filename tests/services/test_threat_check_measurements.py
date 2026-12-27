"""The pure parts of the Phase 282 measurement scripts (AC-11, AC-12).

`scripts/threat_check/measure_supply.py` sorts counted candidates into the cells of the fill grid;
`scripts/threat_check/score_gaming.py` plays two thoughtless strategies with the app's grader.
Neither touches a database or an engine here.
"""

from __future__ import annotations

import chess
import pytest

from app.models.threat_check import AnswerKind, QuestionVerdict
from app.services.threat_check_rules import (
    BETTER_MOVE_POINTS,
    NO_THREAT_POINTS,
    POOL_FILL_CELL_TARGET,
    SMALLER_THREAT_POINTS,
    THREAT_POINTS,
    pool_fill_cells,
)
from scripts.threat_check import measure_supply, score_gaming
from scripts.threat_check.score_gaming import Question

# White to move; once White passes, Black can take the queen on d4 with the pawn on e5 or the
# knight on c6, or the pawn on a2 with the rook on a8.
_CAPTURES_FEN = "r3k3/8/2n5/4p3/3Q4/8/P7/4K3 w - - 0 1"
_QUIET_FEN = "4k3/8/8/8/8/8/8/4K3 w - - 0 1"


def _question(
    verdict: QuestionVerdict,
    *,
    fen: str = _CAPTURES_FEN,
    key: tuple[str, ...] = (),
    smaller: tuple[str, ...] = (),
    lines: tuple[str, ...] | None = None,
) -> Question:
    return Question(
        board=chess.Board(fen),
        verdict=verdict,
        key_ucis=key,
        smaller_ucis=smaller,
        line_ucis=key + smaller if lines is None else lines,
        es_before=0.5,
    )


class TestTopCapture:
    def test_takes_the_most_valuable_piece_with_the_least_valuable_attacker(self) -> None:
        # The queen, by the pawn and not by the knight.
        assert score_gaming.top_capture(chess.Board(_CAPTURES_FEN)) == "e5d4"

    def test_value_of_the_victim_comes_before_the_attacker(self) -> None:
        # Queen takes queen outranks pawn takes pawn, though the pawn is the cheaper attacker.
        board = chess.Board("3qk3/8/8/8/1p1Q4/P7/8/4K3 w - - 0 1")
        assert score_gaming.top_capture(board) == "d8d4"

    def test_no_capture_means_no_arrow(self) -> None:
        assert score_gaming.top_capture(chess.Board(_QUIET_FEN)) is None
        answer = score_gaming.always_top_capture(_question(QuestionVerdict.NONE, fen=_QUIET_FEN))
        assert answer.kind == AnswerKind.NO_THREAT

    def test_the_arrow_is_the_opponents_move_after_a_pass(self) -> None:
        # Black to move in the game: the arrow is still Black's reply to... nothing. With White to
        # move in the position, White's own captures are never the answer.
        board = chess.Board("4k3/8/8/3p4/4P3/8/8/4K3 w - - 0 1")
        assert score_gaming.top_capture(board) == "d5e4"


class TestTopCaptureReviewFixes:
    """Review findings (Phase 282, D11)."""

    def test_the_king_is_the_most_valuable_attacker_not_the_cheapest(self) -> None:
        # Once White passes, Black can take the rook on d4 with the king or with the knight.
        board = chess.Board("8/8/2n5/8/3R4/4k3/8/K7 w - - 0 1")
        assert score_gaming.top_capture(board) == "c6d4"

    def test_a_capture_that_promotes_is_drawn_as_the_queen(self) -> None:
        board = chess.Board("4k3/8/8/8/8/8/1p6/R3K3 w - - 0 1")
        assert score_gaming.top_capture(board) == "b2a1q"


class TestPlay:
    def test_each_question_on_its_own(self) -> None:
        questions = [
            _question(QuestionVerdict.THREAT, key=("e5d4",)),
            _question(QuestionVerdict.NONE, lines=()),
            _question(QuestionVerdict.THREAT, key=("a8a2",), smaller=("e5d4",)),
        ]
        possible = 2 * THREAT_POINTS + NO_THREAT_POINTS
        silent = score_gaming.play_questions(
            questions, score_gaming.always_no_threat, reading="strict"
        )
        assert (silent.right, silent.scored, silent.possible) == (1, NO_THREAT_POINTS, possible)
        # The capture is the key once, a false alarm once and a smaller threat once.
        greedy = score_gaming.play_questions(
            questions, score_gaming.always_top_capture, reading="strict"
        )
        assert (greedy.right, greedy.scored) == (2, THREAT_POINTS + SMALLER_THREAT_POINTS)
        assert greedy.possible == possible

    def test_a_window_is_played_through_after_a_wrong_answer(self) -> None:
        window = [
            _question(QuestionVerdict.NONE, lines=()),
            _question(QuestionVerdict.THREAT, key=("e5d4",)),
            _question(QuestionVerdict.NONE, fen=_QUIET_FEN),
        ]
        possible = 2 * NO_THREAT_POINTS + THREAT_POINTS + BETTER_MOVE_POINTS
        # Phase 283. No threat: right, the threat is missed, and the last question is still asked.
        silent = score_gaming.play_windows(
            [window], score_gaming.always_no_threat, reading="strict"
        )
        assert (silent.questions, silent.right, silent.scored) == (3, 2, 2 * NO_THREAT_POINTS)
        assert silent.possible == possible
        # The capture: a false alarm on the first question, then the threat is caught. The last
        # position has no capture, so the strategy presses No threat there.
        greedy = score_gaming.play_windows(
            [window], score_gaming.always_top_capture, reading="strict"
        )
        assert (greedy.questions, greedy.right, greedy.scored, greedy.possible) == (
            3,
            2,
            THREAT_POINTS + NO_THREAT_POINTS,
            possible,
        )
        assert silent.better_moves == greedy.better_moves == 1

    def test_the_better_move_is_on_offer_in_every_window(self) -> None:
        # D-33: whatever the answer to the last question was, a miss included.
        window = [
            _question(QuestionVerdict.NONE, lines=()),
            _question(QuestionVerdict.THREAT, key=("e5d4",)),
        ]
        silent = score_gaming.play_windows(
            [window], score_gaming.always_no_threat, reading="strict"
        )
        assert (silent.right, silent.better_moves) == (1, 1)
        # One row, both bounds: the points never earned and always earned.
        assert silent.window_row("x") == (
            "| x | 1 of 2 (50.0%) | 1 | 1 of 7 (14.3%) | 4 of 7 (57.1%) |"
        )

    def test_generous_accepts_an_arrow_outside_the_lines_only_without_a_threat(self) -> None:
        none = _question(QuestionVerdict.NONE, lines=())
        threat = _question(QuestionVerdict.THREAT, key=("a8a2",), lines=("a8a2",))
        answer = score_gaming.always_top_capture(none)
        assert score_gaming.points_for(none, answer, reading="strict") == (0, False)
        assert score_gaming.points_for(none, answer, reading="generous") == (NO_THREAT_POINTS, True)
        # A threat question's key is not widened by a near line.
        assert score_gaming.points_for(threat, answer, reading="generous") == (0, False)

    def test_an_arrow_among_the_stored_lines_is_never_read_generously(self) -> None:
        # The capture is one of the question's graded lines and not accepted: a false alarm, with
        # or without the generous reading.
        none = _question(QuestionVerdict.NONE, lines=("e5d4",))
        answer = score_gaming.always_top_capture(none)
        assert score_gaming.points_for(none, answer, reading="generous") == (0, False)

    def test_a_searched_line_decides_an_arrow_outside_the_lines(self) -> None:
        none = _question(QuestionVerdict.NONE, lines=())
        answer = score_gaming.always_top_capture(none)
        key = (none.board.fen(), "e5d4")
        try:
            score_gaming._SEARCHED[key] = "near"
            assert score_gaming.points_for(none, answer, reading="searched") == (
                NO_THREAT_POINTS,
                True,
            )
            score_gaming._SEARCHED[key] = "quiet"
            assert score_gaming.points_for(none, answer, reading="searched") == (0, False)
        finally:
            score_gaming._SEARCHED.pop(key, None)

    def test_the_reference_score_of_a_trainer_with_a_fixed_accuracy(self) -> None:
        window = [
            _question(QuestionVerdict.NONE, lines=()),
            _question(QuestionVerdict.THREAT, key=("e5d4",)),
        ]
        possible = NO_THREAT_POINTS + THREAT_POINTS + BETTER_MOVE_POINTS
        # Phase 283: every question is asked, and the better move follows the last one whatever
        # the answers were.
        never = 0.5 * NO_THREAT_POINTS + 0.5 * THREAT_POINTS
        always = never + BETTER_MOVE_POINTS
        score = score_gaming.score_for_accuracy
        assert score([window], 0.5, better_move=False) == pytest.approx(100 * never / possible)
        assert score([window], 0.5, better_move=True) == pytest.approx(100 * always / possible)
        assert score([window], 1.0, better_move=True) == pytest.approx(100.0)
        assert score([], 0.5, better_move=True) == 0.0

    def test_the_table_has_one_capture_row_with_the_engine_and_two_without(self) -> None:
        assert [row[2] for row in score_gaming.strategies(searched=True)] == ["strict", "searched"]
        assert [row[2] for row in score_gaming.strategies(searched=False)] == [
            "strict",
            "strict",
            "generous",
        ]


class TestSupply:
    @staticmethod
    def _row(raw_bin: int, anchors: int, games: int, **overrides: object) -> dict[str, object]:
        # A lichess blitz rating is its own pinned Elo.
        row: dict[str, object] = {
            "platform": "lichess",
            "tc": "blitz",
            "corr": False,
            "bin": raw_bin,
            "anchors": anchors,
            "games": games,
        }
        row.update(overrides)
        return row

    def test_groups_are_summed_into_their_cell(self) -> None:
        cells = measure_supply.supply_per_cell(
            [self._row(1500, 100, 40), self._row(1550, 20, 10), self._row(1600, 7, 3)]
        )
        by_low = {cell.low: cell for cell in cells}
        assert [(c.low, c.high) for c in cells] == pool_fill_cells()
        assert (by_low[1500].candidates, by_low[1500].games) == (120, 50)
        assert (by_low[1600].candidates, by_low[1600].games) == (7, 3)
        assert sum(c.candidates for c in cells) == 127

    def test_ratings_off_the_ladder_land_in_the_end_cells(self) -> None:
        cells = measure_supply.supply_per_cell([self._row(300, 5, 5), self._row(2900, 9, 9)])
        assert (cells[0].low, cells[0].candidates) == (600, 5)
        assert (cells[-1].high, cells[-1].candidates) == (2600, 9)

    def test_a_group_without_a_rating_is_left_out(self) -> None:
        cells = measure_supply.supply_per_cell([self._row(1500, 4, 4, bin=None)])
        assert sum(c.candidates for c in cells) == 0

    def test_windows_supported_is_capped_by_the_games_and_the_yield(self) -> None:
        many_per_game = measure_supply.CellSupply(1500, 1600, candidates=4000, games=50)
        assert many_per_game.windows_supported == 50
        few = measure_supply.CellSupply(1500, 1600, candidates=100, games=90)
        assert few.windows_supported == int(100 * measure_supply.PLANNED_YIELD)

    def test_the_report_names_the_cells_that_cannot_reach_the_target(self) -> None:
        enough = POOL_FILL_CELL_TARGET * 8
        rows = [self._row(low, enough, enough) for low, _ in pool_fill_cells() if low != 2400]
        report = measure_supply.render(measure_supply.supply_per_cell(rows), source="test rows")
        assert "- Cells that cannot reach the target: 2400 to 2500" in report
        assert "| 2400 to 2500 | 0 | 0 | 0 |" in report
        full = measure_supply.render(
            measure_supply.supply_per_cell([*rows, self._row(2400, enough, enough)]),
            source="test rows",
        )
        assert "- Cells that cannot reach the target: none" in full


def test_the_report_says_how_many_searches_found_no_line() -> None:
    """Review finding (Phase 282, D11): a search without a line reads as a wrong arrow, and a
    dead engine looked like a strict reading because the failures were not counted."""
    report = score_gaming.render([], None, searches=score_gaming.Searches(run=5, failed=2))
    assert "5 searches, 2 without a line" in report
