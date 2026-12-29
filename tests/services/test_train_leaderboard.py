"""Unit tests for app.services.train_leaderboard. DB-free.

Every test builds WeeklyAggregate / SolveTotals values directly. Test names carry a
rule token (window, display_name, accuracy_percent, qualify, rank, slice,
hidden, guest, without_session, totals_without, tier, final_standings, medal_for,
last_week, podium, viewer_final_rank, tally, visible_keys) so the VALIDATION map can select them with pytest -k.
"""

from __future__ import annotations

import dataclasses
import datetime
import re
from pathlib import Path
from typing import get_args

import pytest

from app.models.train_weekly_standing import Medal
from app.repositories.train_leaderboard_repository import (
    WindowAggregate,
    WindowTotals,
    SolveTotals,
    WeeklyAggregate,
)
from app.repositories.train_medals_repository import StandingRow, TallyCount
from app.schemas.train import LeaderboardBoardKind
from app.services.train_leaderboard import (
    ACCURACY_QUALIFY_MIN_PUZZLES,
    ANONYMOUS_DISPLAY_NAME,
    BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS,
    THREAT_CHECK_SCORE_QUALIFY_MIN_WINDOWS,
    BOARD_KINDS,
    DELETED_USER_DISPLAY_NAME,
    LEADERBOARD_TOP_N,
    ZERO_TALLY,
    Board,
    BoardRow,
    LastWeek,
    MedalTally,
    PodiumEntry,
    accuracy_percent,
    aggregates_for_board,
    build_board,
    build_last_week,
    build_leaderboard,
    display_name,
    final_standings,
    fold_medal_tallies,
    medal_for,
    puzzles_to_qualify,
    totals_without,
    resolve_viewer_visibility,
    score_percent,
    visible_keys,
    week_window,
)

UTC = datetime.UTC


def _agg(
    user_id: int,
    *,
    points: int = 0,
    puzzles: int = 1,
    non_filler_points: int | None = None,
    non_filler_puzzles: int | None = None,
    name: str | None = None,
    chess_com: str | None = None,
    is_guest: bool = False,
    hidden: bool = False,
) -> WeeklyAggregate:
    """A weekly aggregate; the non-filler totals default to the all-solves totals."""
    return WeeklyAggregate(
        user_id=user_id,
        totals=SolveTotals(
            points=points,
            puzzles=puzzles,
            non_filler_points=points if non_filler_points is None else non_filler_points,
            non_filler_puzzles=puzzles if non_filler_puzzles is None else non_filler_puzzles,
        ),
        lichess_username=name if name is not None else f"user{user_id:02d}",
        chess_com_username=chess_com,
        is_guest=is_guest,
        leaderboard_hidden=hidden,
    )


def _rk(row: BoardRow) -> int:
    """A row's rank, asserted numeric (Points rows are always ranked)."""
    assert row.rank is not None
    return row.rank


def _points(aggs: list[WeeklyAggregate], viewer_id: int) -> Board:
    return build_board("points", aggs, viewer_id=viewer_id, viewer_visibility="public")


def _accuracy(aggs: list[WeeklyAggregate], viewer_id: int) -> Board:
    return build_board("accuracy", aggs, viewer_id=viewer_id, viewer_visibility="public")


# --- window -----------------------------------------------------------------


def test_window_midweek_is_monday_to_next_monday_utc() -> None:
    start, end = week_window(datetime.datetime(2031, 1, 8, 12, 0, tzinfo=UTC))
    assert start == datetime.datetime(2031, 1, 6, tzinfo=UTC)
    assert end == datetime.datetime(2031, 1, 13, tzinfo=UTC)


def test_window_monday_midnight_belongs_to_the_new_week() -> None:
    start, _ = week_window(datetime.datetime(2031, 1, 13, 0, 0, 0, tzinfo=UTC))
    assert start == datetime.datetime(2031, 1, 13, tzinfo=UTC)


def test_window_sunday_last_microsecond_belongs_to_the_ending_week() -> None:
    start, end = week_window(datetime.datetime(2031, 1, 12, 23, 59, 59, 999999, tzinfo=UTC))
    assert start == datetime.datetime(2031, 1, 6, tzinfo=UTC)
    assert end == datetime.datetime(2031, 1, 13, tzinfo=UTC)


def test_window_deadline_splits_adjacent_weeks_without_overlap() -> None:
    """A session spanning the deadline splits by timestamp: [start, end) is half-open."""
    _, ending_week_end = week_window(datetime.datetime(2031, 1, 12, 23, 59, 59, 999999, tzinfo=UTC))
    new_week_start, _ = week_window(datetime.datetime(2031, 1, 13, 0, 0, 0, tzinfo=UTC))
    assert ending_week_end == new_week_start


def test_window_converts_aware_non_utc_input_to_utc_first() -> None:
    # Monday 01:00 at +14:00 is Sunday 11:00 UTC, so it is still the previous week.
    plus_14 = datetime.timezone(datetime.timedelta(hours=14))
    start, _ = week_window(datetime.datetime(2031, 1, 13, 1, 0, tzinfo=plus_14))
    assert start == datetime.datetime(2031, 1, 6, tzinfo=UTC)


def test_window_seconds_remaining_counts_down_to_the_deadline() -> None:
    now = datetime.datetime(2031, 1, 12, 23, 0, tzinfo=UTC)
    start, end = week_window(now)
    board = build_leaderboard(
        [],
        viewer_id=1,
        viewer_visibility="public",
        week_start=start,
        week_end=end,
        now_utc=now,
    )
    assert board.seconds_remaining == 3600


def test_window_seconds_remaining_rounds_up_inside_the_last_second() -> None:
    # Truncating to 0 here let the client roll over before the server's reset.
    now = datetime.datetime(2031, 1, 12, 23, 59, 59, 500_000, tzinfo=UTC)
    start, end = week_window(now)
    board = build_leaderboard(
        [],
        viewer_id=1,
        viewer_visibility="public",
        week_start=start,
        week_end=end,
        now_utc=now,
    )
    assert board.seconds_remaining == 1


# --- display_name -----------------------------------------------------------


@pytest.mark.parametrize(
    ("lichess", "chess_com", "expected"),
    [
        ("magnus", None, "magnus"),
        (None, "hikaru", "hikaru"),
        ("magnus", "hikaru", "magnus"),
        (None, None, ANONYMOUS_DISPLAY_NAME),
        ("", None, ANONYMOUS_DISPLAY_NAME),
        ("   ", "   ", ANONYMOUS_DISPLAY_NAME),
        ("   ", "hikaru", "hikaru"),
        ("  magnus ", None, "magnus"),
    ],
)
def test_display_name_precedence_and_blank_handling(
    lichess: str | None, chess_com: str | None, expected: str
) -> None:
    assert display_name(lichess, chess_com) == expected


# --- accuracy_percent -------------------------------------------------------


@pytest.mark.parametrize(
    ("non_filler_points", "non_filler_puzzles", "expected"),
    [(20, 9, 74), (27, 9, 100), (0, 5, 0), (5, 0, None)],
)
def test_accuracy_percent_is_a_floored_integer(
    non_filler_points: int, non_filler_puzzles: int, expected: int | None
) -> None:
    assert accuracy_percent(non_filler_points, non_filler_puzzles) == expected


# --- qualify ----------------------------------------------------------------


def test_qualify_below_the_minimum_is_tentative_with_puzzles_to_go() -> None:
    board = _accuracy([_agg(1, points=57, puzzles=19)], viewer_id=1)
    assert board.viewer is not None
    assert board.viewer.tentative is True
    assert board.viewer.puzzles_to_qualify == 1
    assert board.rows[0].tentative is True
    assert board.viewer.rank is None
    assert board.rows[0].rank is None


def test_qualify_at_the_minimum_is_no_longer_tentative() -> None:
    board = _accuracy([_agg(1, points=60, puzzles=ACCURACY_QUALIFY_MIN_PUZZLES)], viewer_id=1)
    assert board.viewer is not None
    assert board.viewer.tentative is False
    assert board.viewer.puzzles_to_qualify == 0
    assert board.rows[0].tentative is False


def test_qualify_filler_only_user_has_no_accuracy_entry_but_a_points_row() -> None:
    filler_only = _agg(1, points=9, puzzles=3, non_filler_points=0, non_filler_puzzles=0)
    accuracy = _accuracy([filler_only], viewer_id=1)
    points = _points([filler_only], viewer_id=1)
    assert accuracy.viewer is None
    assert accuracy.rows == ()
    assert points.viewer is not None
    assert points.viewer.rank == 1
    assert points.viewer.puzzles_to_qualify == 0


def test_qualify_counts_only_non_filler_puzzles_on_the_accuracy_board() -> None:
    mixed = _agg(1, points=30, puzzles=10, non_filler_points=6, non_filler_puzzles=2)
    row = _accuracy([mixed], viewer_id=1).rows[0]
    assert (row.value, row.puzzles) == (100, 2)
    assert _points([mixed], viewer_id=1).rows[0].puzzles == 10


@pytest.mark.parametrize(("done", "left"), [(0, 20), (19, 1), (20, 0), (35, 0)])
def test_qualify_puzzles_to_qualify_never_goes_negative(done: int, left: int) -> None:
    assert puzzles_to_qualify(done) == left


# --- rank -------------------------------------------------------------------


def test_rank_ties_share_a_competition_rank() -> None:
    aggs = [
        _agg(1, points=10),
        _agg(2, points=10),
        _agg(3, points=10),
        _agg(4, points=7),
    ]
    board = _points(aggs, viewer_id=4)
    assert [r.rank for r in board.rows] == [1, 1, 1, 4]
    assert board.viewer is not None
    assert board.viewer.rank == 4


def test_rank_within_a_tie_lists_the_row_with_more_puzzles_first() -> None:
    aggs = [
        _agg(1, points=10, puzzles=2, name="few"),
        _agg(2, points=10, puzzles=6, name="many"),
        _agg(3, points=10, puzzles=4, name="mid"),
    ]
    assert [r.name for r in _points(aggs, viewer_id=1).rows] == ["many", "mid", "few"]


def test_rank_equal_value_and_puzzles_fall_back_to_casefolded_name() -> None:
    aggs = [
        _agg(1, points=10, puzzles=3, name="bravo"),
        _agg(2, points=10, puzzles=3, name="Alpha"),
        _agg(3, points=10, puzzles=3, name="charlie"),
    ]
    assert [r.name for r in _points(aggs, viewer_id=1).rows] == ["Alpha", "bravo", "charlie"]


def test_rank_accuracy_equal_percent_ranks_more_puzzles_higher() -> None:
    # 56/63 = 88.9% and 64/72 = 88.9% both floor to 88; puzzles breaks the rank, not just
    # the order. All three are qualified (20+ puzzles), so all are ranked.
    aggs = [
        _agg(1, points=56, puzzles=21),  # 56/63 -> 88
        _agg(2, points=64, puzzles=24),  # 64/72 -> 88
        _agg(3, points=60, puzzles=20),  # 100
    ]
    board = _accuracy(aggs, viewer_id=1)
    assert [(r.rank, r.value, r.puzzles) for r in board.rows] == [
        (1, 100, 20),
        (2, 88, 24),
        (3, 88, 21),
    ]


def test_rank_accuracy_equal_percent_and_puzzles_share_a_rank() -> None:
    aggs = [
        _agg(1, points=45, puzzles=20, name="bravo"),  # 75
        _agg(2, points=45, puzzles=20, name="alpha"),  # 75
        _agg(3, points=30, puzzles=20, name="low"),  # 50
    ]
    board = _accuracy(aggs, viewer_id=1)
    assert [(r.name, r.rank) for r in board.rows] == [("alpha", 1), ("bravo", 1), ("low", 3)]


def test_rank_points_ties_ignore_puzzles() -> None:
    aggs = [_agg(1, points=10, puzzles=2), _agg(2, points=10, puzzles=6)]
    assert [r.rank for r in _points(aggs, viewer_id=1).rows] == [1, 1]


# --- slice ------------------------------------------------------------------

_SLICE_SIZE = 12


def _ladder(size: int) -> list[WeeklyAggregate]:
    """`size` users with strictly descending points: user j holds rank j + 1."""
    return [_agg(j + 1, points=(size - j) * 10) for j in range(size)]


@pytest.mark.parametrize(
    ("viewer_index", "shown", "gap_position"),
    [
        (0, list(range(0, 5)), None),
        (4, list(range(0, 7)), None),
        (5, list(range(0, 8)), None),
        (6, list(range(0, 9)), None),
        (7, list(range(0, 10)), None),
        (8, [0, 1, 2, 3, 4, 6, 7, 8, 9, 10], 6),
        (11, [0, 1, 2, 3, 4, 9, 10, 11], 9),
    ],
)
def test_slice_top_n_plus_viewer_neighbours_with_single_gap(
    viewer_index: int, shown: list[int], gap_position: int | None
) -> None:
    board = _points(_ladder(_SLICE_SIZE), viewer_id=viewer_index + 1)
    assert [_rk(r) - 1 for r in board.rows] == shown
    gap_positions = [_rk(r) - 1 for r in board.rows if r.gap_before]
    assert gap_positions == ([] if gap_position is None else [gap_position])
    # Every slice of the 12-row ladder cuts ranks below it except the viewer at the bottom.
    trailing = [_rk(r) - 1 for r in board.rows if r.gap_after]
    assert trailing == ([] if shown[-1] == _SLICE_SIZE - 1 else [shown[-1]])
    viewer_rows = [r for r in board.rows if r.is_viewer]
    assert [_rk(r) - 1 for r in viewer_rows] == [viewer_index]


def test_slice_short_board_returns_every_row() -> None:
    for viewer_id in (1, 2, 3):
        board = _points(_ladder(3), viewer_id=viewer_id)
        assert len(board.rows) == 3
        assert not any(r.gap_before for r in board.rows)
        assert not any(r.gap_after for r in board.rows)


def test_slice_window_reaching_the_last_row_has_no_trailing_gap() -> None:
    # Viewer at index 5 of 8: neighbours reach index 7, the bottom of the board.
    board = _points(_ladder(8), viewer_id=6)
    assert len(board.rows) == 8
    assert not any(r.gap_after for r in board.rows)


def test_slice_without_a_viewer_entry_returns_only_the_top_n() -> None:
    aggs = _ladder(_SLICE_SIZE)
    board = _points(aggs, viewer_id=999)
    assert len(board.rows) == LEADERBOARD_TOP_N
    assert board.viewer is None
    assert not any(r.is_viewer for r in board.rows)
    assert [r.gap_after for r in board.rows] == [False] * (LEADERBOARD_TOP_N - 1) + [True]


# --- hidden -----------------------------------------------------------------


def test_hidden_user_is_absent_from_a_public_viewers_board_and_rank() -> None:
    aggs = [
        _agg(1, points=100, name="hiddenleader", hidden=True),
        _agg(2, points=20, name="visible"),
        _agg(3, points=10, name="viewer"),
    ]
    board = _points(aggs, viewer_id=3)
    assert [r.name for r in board.rows] == ["visible", "viewer"]
    assert board.viewer is not None
    assert board.viewer.rank == 2


def test_hidden_viewer_gets_a_private_would_be_row_among_visible_users() -> None:
    aggs = [
        _agg(1, points=10, name="alpha"),
        _agg(2, points=6, name="bravo"),
        _agg(3, points=8, name="me", hidden=True),
    ]
    board = build_board("points", aggs, viewer_id=3, viewer_visibility="hidden")
    assert [(r.rank, r.name, r.visibility, r.is_viewer) for r in board.rows] == [
        (1, "alpha", "public", False),
        (2, "me", "hidden", True),
        (3, "bravo", "public", False),
    ]
    assert board.viewer is not None
    assert (board.viewer.rank, board.viewer.visibility) == (2, "hidden")
    # A different public viewer never sees the hidden user and ranks without them.
    other_view = _points(aggs, viewer_id=2)
    assert [(r.rank, r.name) for r in other_view.rows] == [(1, "alpha"), (2, "bravo")]


# --- guest ------------------------------------------------------------------


def test_guest_never_appears_on_or_shifts_a_registered_viewers_board() -> None:
    aggs = [
        _agg(1, points=50, puzzles=20, name="ghost", is_guest=True),
        _agg(2, points=20, puzzles=20, name="registered"),
        _agg(3, points=10, puzzles=20, name="viewer"),
    ]
    for kind in ("points", "accuracy"):
        board = build_board(kind, aggs, viewer_id=3, viewer_visibility="public")
        assert "ghost" not in [r.name for r in board.rows]
        assert board.viewer is not None
        assert board.viewer.rank == 2


def test_guest_viewer_gets_a_ghost_row_at_the_would_be_rank() -> None:
    aggs = [
        _agg(1, points=30, name="alpha"),
        _agg(2, points=10, name="bravo"),
        _agg(3, points=20, name="me", is_guest=True),
    ]
    visibility = resolve_viewer_visibility(is_guest=True, leaderboard_hidden=False)
    assert visibility == "guest"
    board = build_board("points", aggs, viewer_id=3, viewer_visibility=visibility)
    assert [(r.rank, r.name, r.visibility) for r in board.rows] == [
        (1, "alpha", "public"),
        (2, "me", "guest"),
        (3, "bravo", "public"),
    ]
    assert board.viewer is not None
    assert board.viewer.visibility == "guest"


def test_guest_visibility_wins_over_hidden_and_public_is_the_default() -> None:
    assert resolve_viewer_visibility(is_guest=True, leaderboard_hidden=True) == "guest"
    assert resolve_viewer_visibility(is_guest=False, leaderboard_hidden=True) == "hidden"
    assert resolve_viewer_visibility(is_guest=False, leaderboard_hidden=False) == "public"


# --- without_session -------------------------------------------


def _contribution(
    points: int,
    puzzles: int,
    non_filler_points: int | None = None,
    non_filler_puzzles: int | None = None,
) -> SolveTotals:
    return SolveTotals(
        points=points,
        puzzles=puzzles,
        non_filler_points=points if non_filler_points is None else non_filler_points,
        non_filler_puzzles=puzzles if non_filler_puzzles is None else non_filler_puzzles,
    )


def test_without_session_points_ranks_the_remaining_total_against_unchanged_others() -> None:
    aggs = [
        _agg(1, points=25, puzzles=10, name="alpha"),
        _agg(2, points=20, puzzles=10, name="bravo"),
        _agg(3, points=15, puzzles=10, name="charlie"),
        _agg(9, points=30, puzzles=10, name="viewer"),
    ]
    board = build_board(
        "points",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=12, puzzles=4),
    )
    assert board.viewer is not None
    assert board.viewer.rank == 1
    # 30 - 12 = 18: behind 25 and 20, ahead of 15.
    assert board.viewer.rank_without_session == 3


def test_without_session_is_none_when_the_session_was_everything_or_absent() -> None:
    aggs = [_agg(1, points=20, puzzles=5, name="alpha"), _agg(2, points=9, puzzles=3, name="me")]
    everything = build_board(
        "points",
        aggs,
        viewer_id=2,
        viewer_visibility="public",
        session_contribution=_contribution(points=9, puzzles=3),
    )
    absent = build_board("points", aggs, viewer_id=2, viewer_visibility="public")
    assert everything.viewer is not None and absent.viewer is not None
    assert everything.viewer.rank_without_session is None
    assert absent.viewer.rank_without_session is None
    accuracy = build_board(
        "accuracy",
        aggs,
        viewer_id=2,
        viewer_visibility="public",
        session_contribution=_contribution(points=9, puzzles=3),
    )
    assert accuracy.viewer is not None
    assert accuracy.viewer.rank_without_session is None


def test_without_session_viewer_without_an_entry_has_no_standing() -> None:
    # A filler-only viewer has a Points entry but no Accuracy entry.
    aggs = [
        _agg(1, points=20, puzzles=5, name="alpha"),
        _agg(2, points=6, puzzles=2, non_filler_points=0, non_filler_puzzles=0, name="me"),
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=2,
        viewer_visibility="public",
        session_contribution=_contribution(
            points=6, puzzles=2, non_filler_points=0, non_filler_puzzles=0
        ),
    )
    assert board.viewer is None


def test_without_session_accuracy_can_improve_and_is_returned_unclamped() -> None:
    # Strong earlier solves (20 puzzles at 100 percent) plus a weak session (10 puzzles
    # at 0 percent): 66 percent with the session, 100 percent without it. The 20 remaining
    # puzzles keep the viewer qualified, so the delta is still computed.
    aggs = [
        _agg(1, points=60, puzzles=20, name="rival"),  # 100 percent
        _agg(2, points=45, puzzles=20, name="mid"),  # 75 percent
        _agg(9, points=60, puzzles=30, name="viewer"),  # 66 percent
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=0, puzzles=10),
    )
    assert board.viewer is not None
    assert board.viewer.rank == 3
    # Without the weak session the viewer is at 100 percent and ties for first.
    assert board.viewer.rank_without_session == 1
    assert board.viewer.rank_without_session < board.viewer.rank


def test_without_session_hidden_viewer_counts_only_visible_others() -> None:
    aggs = [
        _agg(1, points=50, puzzles=10, name="hiddenleader", hidden=True),
        _agg(2, points=45, puzzles=10, name="ghost", is_guest=True),
        _agg(3, points=20, puzzles=10, name="visible"),
        _agg(9, points=40, puzzles=10, name="me", hidden=True),
    ]
    board = build_board(
        "points",
        aggs,
        viewer_id=9,
        viewer_visibility="hidden",
        session_contribution=_contribution(points=15, puzzles=3),
    )
    assert board.viewer is not None
    # 40 beats the only visible other (20) for rank 1; 25 still does.
    assert board.viewer.rank == 1
    assert board.viewer.rank_without_session == 1


def test_without_session_accuracy_equal_percent_counts_others_with_more_puzzles() -> None:
    # Without the session the viewer is 60/20 = 100 percent on 20 puzzles: the rival at
    # 100 percent on 30 puzzles ranks ahead, the one on 20 puzzles ties.
    aggs = [
        _agg(1, points=90, puzzles=30, name="busy"),  # 100, 30 puzzles
        _agg(2, points=60, puzzles=20, name="even"),  # 100, 20 puzzles
        _agg(9, points=60, puzzles=30, name="viewer"),  # 66 with, 100 without
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=0, puzzles=10),
    )
    assert board.viewer is not None
    assert board.viewer.rank == 3
    assert board.viewer.rank_without_session == 2


def test_totals_without_subtracts_each_field_and_clamps_at_zero() -> None:
    total = SolveTotals(points=10, puzzles=4, non_filler_points=8, non_filler_puzzles=3)
    assert totals_without(total, SolveTotals(3, 1, 2, 1)) == SolveTotals(7, 3, 6, 2)
    assert totals_without(total, SolveTotals(99, 99, 99, 99)) == SolveTotals(0, 0, 0, 0)


# --- tier (qualified first, tentative unranked below) -------


def test_tier_qualified_user_outranks_tentative_users_at_a_higher_percent() -> None:
    aggs = [
        _agg(1, points=30, puzzles=20, name="steady"),  # 50 percent, qualified
        _agg(2, points=3, puzzles=1, name="lucky"),  # 100 percent, 1 puzzle
        _agg(3, points=57, puzzles=19, name="almost"),  # 100 percent, 19 puzzles
    ]
    board = _accuracy(aggs, viewer_id=1)
    assert [(r.name, r.rank, r.tentative) for r in board.rows] == [
        ("steady", 1, False),
        ("almost", None, True),
        ("lucky", None, True),
    ]


def test_tier_tentative_rows_order_by_puzzles_then_value_then_name() -> None:
    aggs = [
        _agg(1, points=3 * 2, puzzles=2, name="bravo"),  # 2 puzzles, 100
        _agg(2, points=3 * 2, puzzles=2, name="Alpha"),  # 2 puzzles, 100
        _agg(3, points=15, puzzles=10, name="fifty"),  # 10 puzzles, 50
        _agg(4, points=27, puzzles=10, name="ninety"),  # 10 puzzles, 90
    ]
    board = _accuracy(aggs, viewer_id=1)
    assert [r.name for r in board.rows] == ["ninety", "fifty", "Alpha", "bravo"]
    assert all(r.rank is None and r.tentative for r in board.rows)


def test_tier_competition_ranks_among_qualified_ignore_tentative_rows() -> None:
    aggs = [
        _agg(1, points=60, puzzles=20, name="top"),  # 100
        _agg(2, points=56, puzzles=21, name="tie_a"),  # 88
        _agg(3, points=64, puzzles=24, name="tie_b"),  # 88
        _agg(4, points=3, puzzles=1, name="tentative"),
    ]
    board = _accuracy(aggs, viewer_id=1)
    assert [(r.name, r.rank) for r in board.rows] == [
        ("top", 1),
        ("tie_b", 2),
        ("tie_a", 3),
        ("tentative", None),
    ]


def test_tier_all_tentative_week_shows_the_five_most_active() -> None:
    aggs = [_agg(i, points=3 * (i + 1), puzzles=i + 1) for i in range(1, 9)]
    board = _accuracy(aggs, viewer_id=999)
    assert [r.puzzles for r in board.rows] == [9, 8, 7, 6, 5]
    assert all(r.rank is None for r in board.rows)


def test_tier_slice_windows_over_the_combined_qualified_then_tentative_list() -> None:
    qualified = [_agg(i, points=60 - i, puzzles=20, name=f"q{i}") for i in (1, 2, 3)]
    tentative = [_agg(i, points=3 * (23 - i), puzzles=23 - i, name=f"t{i}") for i in range(4, 14)]
    # Tentative puzzles are 19..10 in id order; id 12 (11 puzzles) is the 9th tentative.
    board = _accuracy([*qualified, *tentative], viewer_id=12)
    assert [r.name for r in board.rows] == [
        "q1",
        "q2",
        "q3",
        "t4",
        "t5",
        "t10",
        "t11",
        "t12",
        "t13",
    ]
    assert [r.rank for r in board.rows] == [1, 2, 3, None, None, None, None, None, None]
    assert [r.gap_before for r in board.rows].count(True) == 1
    assert board.rows[5].gap_before is True
    assert board.rows[7].is_viewer is True
    assert board.viewer is not None
    assert board.viewer.rank is None


def test_tier_tentative_viewer_is_unranked_and_gets_no_rank_without_delta() -> None:
    aggs = [
        _agg(1, points=60, puzzles=20, name="qualified"),
        _agg(9, points=15, puzzles=5, name="viewer"),
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=6, puzzles=2),
    )
    assert board.viewer is not None
    assert board.viewer.rank is None
    assert board.viewer.tentative is True
    assert board.viewer.puzzles_to_qualify == 15
    assert board.viewer.rank_without_session is None


def test_tier_session_that_crossed_the_cutoff_has_no_rank_without_delta() -> None:
    # 22 puzzles with the session, 17 without: ranked now, tentative without the session.
    aggs = [
        _agg(1, points=60, puzzles=20, name="qualified"),
        _agg(9, points=66, puzzles=22, name="viewer"),
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=15, puzzles=5),
    )
    assert board.viewer is not None
    assert board.viewer.rank is not None
    assert board.viewer.rank_without_session is None


def test_tier_rank_without_compares_against_qualified_visible_others_only() -> None:
    aggs = [
        _agg(1, points=54, puzzles=20, name="rival"),  # 90
        _agg(2, points=36, puzzles=20, name="low"),  # 60
        _agg(3, points=3, puzzles=1, name="flash"),  # 100, tentative
        _agg(9, points=48, puzzles=30, name="viewer"),  # 53 with, 80 without
    ]
    board = build_board(
        "accuracy",
        aggs,
        viewer_id=9,
        viewer_visibility="public",
        session_contribution=_contribution(points=0, puzzles=10),
    )
    assert board.viewer is not None
    assert board.viewer.rank == 3
    # The tentative 100 percent "flash" does not count ahead of the viewer.
    assert board.viewer.rank_without_session == 2


@pytest.mark.parametrize("visibility", ["guest", "hidden"])
def test_tier_guest_and_hidden_viewers_sit_in_the_tentative_section(visibility: str) -> None:
    aggs = [
        _agg(1, points=30, puzzles=20, name="qualified"),
        _agg(2, points=15, puzzles=5, name="public_tentative"),
        _agg(
            9,
            points=9,
            puzzles=3,
            name="me",
            is_guest=visibility == "guest",
            hidden=visibility == "hidden",
        ),
    ]
    viewer_visibility = resolve_viewer_visibility(
        is_guest=visibility == "guest", leaderboard_hidden=visibility == "hidden"
    )
    board = build_board("accuracy", aggs, viewer_id=9, viewer_visibility=viewer_visibility)
    assert [(r.name, r.rank, r.visibility) for r in board.rows] == [
        ("qualified", 1, "public"),
        ("public_tentative", None, "public"),
        ("me", None, visibility),
    ]
    # A different public viewer sees neither the guest nor the hidden user in any tier.
    other = _accuracy(aggs, viewer_id=2)
    assert [r.name for r in other.rows] == ["qualified", "public_tentative"]


# --- final_standings and medal_for ----------------------------------


def _points_aggs(values: list[int]) -> list[WeeklyAggregate]:
    """One 1-puzzle Points aggregate per value; names user01, user02, ... order ties."""
    return [_agg(i + 1, points=v) for i, v in enumerate(values)]


def _ranks_and_medals(values: list[int]) -> list[tuple[int, Medal | None]]:
    standings = final_standings("points", _points_aggs(values))
    return [(s.final_rank, s.medal) for s in standings]


def test_final_standings_excludes_hidden_users_and_guests() -> None:
    aggs = [
        _agg(1, points=9),
        _agg(2, points=30, hidden=True),
        _agg(3, points=30, is_guest=True),
        _agg(4, points=3),
    ]

    standings = final_standings("points", aggs)

    assert [s.user_id for s in standings] == [1, 4]
    assert [s.final_rank for s in standings] == [1, 2]


def test_final_standings_accuracy_keeps_only_qualified_users() -> None:
    qualified = _agg(1, points=60, puzzles=ACCURACY_QUALIFY_MIN_PUZZLES)
    tentative = _agg(2, points=57, puzzles=ACCURACY_QUALIFY_MIN_PUZZLES - 1)

    standings = final_standings("accuracy", [qualified, tentative])

    assert [(s.user_id, s.final_rank, s.value, s.medal) for s in standings] == [
        (1, 1, 100, Medal.GOLD)
    ]


def test_final_standings_accuracy_puzzles_tiebreak_decides_the_medal() -> None:
    aggs = [
        _agg(1, points=60, puzzles=20),  # 100
        _agg(2, points=56, puzzles=21),  # 88
        _agg(3, points=64, puzzles=24),  # 88, more puzzles
        _agg(4, points=45, puzzles=20),  # 75
    ]

    standings = final_standings("accuracy", aggs)

    assert [(s.user_id, s.final_rank, s.medal) for s in standings] == [
        (1, 1, Medal.GOLD),
        (3, 2, Medal.SILVER),
        (2, 3, Medal.BRONZE),
        (4, 4, None),
    ]


def test_final_standings_zero_point_user_gets_a_row_and_rank_but_no_medal() -> None:
    standings = final_standings("points", [_agg(1, points=0, puzzles=1)])

    assert [(s.final_rank, s.value, s.puzzles, s.medal) for s in standings] == [(1, 0, 1, None)]


def test_final_standings_zero_percent_qualified_accuracy_entry_has_no_medal() -> None:
    standings = final_standings(
        "accuracy", [_agg(1, points=0, puzzles=ACCURACY_QUALIFY_MIN_PUZZLES)]
    )

    assert [(s.final_rank, s.value, s.medal) for s in standings] == [(1, 0, None)]


def test_final_standings_ranks_and_names_equal_the_live_public_board() -> None:
    aggs = [
        _agg(1, points=9),
        _agg(2, points=9),
        _agg(3, points=6),
        _agg(4, points=30, hidden=True),
        _agg(5, points=1),
    ]

    live = _points(aggs, viewer_id=5)
    standings = final_standings("points", aggs)

    assert [(r.rank, r.name) for r in live.rows] == [
        (s.final_rank, s.display_name) for s in standings
    ]


def test_medal_for_olympic_tie_for_first_gives_gold_gold_bronze() -> None:
    assert _ranks_and_medals([9, 9, 5]) == [
        (1, Medal.GOLD),
        (1, Medal.GOLD),
        (3, Medal.BRONZE),
    ]


def test_medal_for_tie_for_second_gives_gold_silver_silver_and_no_bronze() -> None:
    assert _ranks_and_medals([9, 5, 5]) == [
        (1, Medal.GOLD),
        (2, Medal.SILVER),
        (2, Medal.SILVER),
    ]


def test_medal_for_three_way_tie_for_first_gives_three_golds_and_none_for_fourth() -> None:
    assert _ranks_and_medals([9, 9, 9, 5]) == [
        (1, Medal.GOLD),
        (1, Medal.GOLD),
        (1, Medal.GOLD),
        (4, None),
    ]


def test_medal_for_fewer_than_three_entrants_awards_fewer_medals() -> None:
    assert _ranks_and_medals([9, 5]) == [(1, Medal.GOLD), (2, Medal.SILVER)]
    assert _ranks_and_medals([9]) == [(1, Medal.GOLD)]


@pytest.mark.parametrize("rank", [1, 2, 3, 4])
def test_medal_for_a_zero_value_never_earns_a_medal(rank: int) -> None:
    assert medal_for(rank, 0) is None


# --- last_week, podium, viewer_final_rank ----------------------------

_PREV_WEEK = datetime.date(2033, 1, 3)


def _standing(
    name: str,
    *,
    rank: int,
    medal: Medal | None,
    user_id: int | None,
    puzzles: int = 5,
    board: str = "points",
    hidden: bool = False,
) -> StandingRow:
    assert board in ("points", "accuracy")
    return StandingRow(
        board="points" if board == "points" else "accuracy",
        user_id=user_id,
        display_name=name,
        final_rank=rank,
        puzzles=puzzles,
        medal=medal,
        leaderboard_hidden=hidden,
    )


def test_last_week_podium_lists_gold_silver_bronze_then_puzzles_then_name() -> None:
    rows = [
        _standing("zed", rank=2, medal=Medal.SILVER, user_id=3, puzzles=4),
        _standing("amy", rank=2, medal=Medal.SILVER, user_id=4, puzzles=9),
        _standing("bob", rank=2, medal=Medal.SILVER, user_id=5, puzzles=4),
        _standing("cat", rank=1, medal=Medal.GOLD, user_id=6, puzzles=1),
        _standing("dan", rank=4, medal=Medal.BRONZE, user_id=7, puzzles=2),
    ]

    last = build_last_week("points", rows, viewer_id=99, week_start=_PREV_WEEK)

    assert last is not None
    assert [(e.medal, e.name) for e in last.podium] == [
        ("gold", "cat"),
        ("silver", "amy"),
        ("silver", "bob"),
        ("silver", "zed"),
        ("bronze", "dan"),
    ]
    assert last.week_start == _PREV_WEEK


def test_last_week_podium_renders_a_deleted_user_row_as_deleted_user() -> None:
    rows = [_standing("stale name", rank=1, medal=Medal.GOLD, user_id=None)]

    last = build_last_week("points", rows, viewer_id=99, week_start=_PREV_WEEK)

    assert last is not None
    assert [e.name for e in last.podium] == [DELETED_USER_DISPLAY_NAME]


def test_last_week_podium_masks_a_user_hidden_now_for_other_viewers() -> None:
    rows = [_standing("secret", rank=1, medal=Medal.GOLD, user_id=3, hidden=True)]

    last = build_last_week("points", rows, viewer_id=99, week_start=_PREV_WEEK)

    assert last is not None
    assert [e.name for e in last.podium] == [ANONYMOUS_DISPLAY_NAME]


def test_last_week_podium_shows_a_hidden_viewer_their_own_stored_name() -> None:
    rows = [_standing("secret", rank=1, medal=Medal.GOLD, user_id=3, hidden=True)]

    last = build_last_week("points", rows, viewer_id=3, week_start=_PREV_WEEK)

    assert last is not None
    assert [e.name for e in last.podium] == ["secret"]
    assert [e.is_viewer for e in last.podium] == [True]


def test_last_week_podium_marks_only_the_viewers_own_entry() -> None:
    rows = [
        _standing("gold", rank=1, medal=Medal.GOLD, user_id=3),
        _standing("silver", rank=2, medal=Medal.SILVER, user_id=4),
        _standing("gone", rank=3, medal=Medal.BRONZE, user_id=None),
    ]

    on_podium = build_last_week("points", rows, viewer_id=4, week_start=_PREV_WEEK)
    off_podium = build_last_week("points", rows, viewer_id=99, week_start=_PREV_WEEK)

    assert on_podium is not None and off_podium is not None
    assert [e.is_viewer for e in on_podium.podium] == [False, True, False]
    assert [e.is_viewer for e in off_podium.podium] == [False, False, False]


def test_last_week_viewer_final_rank_is_set_only_for_a_non_medal_viewer_row() -> None:
    rows = [
        _standing("gold", rank=1, medal=Medal.GOLD, user_id=3),
        _standing("me", rank=12, medal=None, user_id=7),
    ]

    non_medallist = build_last_week("points", rows, viewer_id=7, week_start=_PREV_WEEK)
    medallist = build_last_week("points", rows, viewer_id=3, week_start=_PREV_WEEK)

    assert non_medallist is not None and non_medallist.viewer_final_rank == 12
    assert medallist is not None and medallist.viewer_final_rank is None
    assert [e.is_viewer for e in medallist.podium] == [True]


def test_accuracy_qualify_min_puzzles_matches_frontend() -> None:
    """The frontend divider copy mirrors the backend threshold; change both together."""
    ts = Path(__file__).resolve().parents[2] / "frontend/src/lib/trainLeaderboard.ts"
    m = re.search(r"export\s+const\s+ACCURACY_QUALIFY_MIN_PUZZLES\s*=\s*(\d+)\s*;", ts.read_text())
    assert m, "could not find export const ACCURACY_QUALIFY_MIN_PUZZLES in trainLeaderboard.ts"
    assert int(m.group(1)) == ACCURACY_QUALIFY_MIN_PUZZLES


def test_last_week_viewer_final_rank_survives_the_viewer_opting_out_since() -> None:
    rows = [_standing("me", rank=12, medal=None, user_id=7, hidden=True)]

    last = build_last_week("points", rows, viewer_id=7, week_start=_PREV_WEEK)

    assert last is not None
    assert last.viewer_final_rank == 12
    assert last.podium == ()


def test_last_week_is_none_without_a_medal_or_a_viewer_row() -> None:
    other_board = [_standing("gold", rank=1, medal=Medal.GOLD, user_id=3, board="accuracy")]
    someone_else_unmedalled = [_standing("x", rank=9, medal=None, user_id=5)]

    assert build_last_week("points", [], viewer_id=7, week_start=_PREV_WEEK) is None
    assert build_last_week("points", other_board, viewer_id=7, week_start=_PREV_WEEK) is None
    assert (
        build_last_week("points", someone_else_unmedalled, viewer_id=7, week_start=_PREV_WEEK)
        is None
    )


def test_last_week_only_reads_rows_of_its_own_board() -> None:
    rows = [
        _standing("p", rank=1, medal=Medal.GOLD, user_id=3, board="points"),
        _standing("a", rank=1, medal=Medal.GOLD, user_id=4, board="accuracy"),
    ]

    accuracy = build_last_week("accuracy", rows, viewer_id=99, week_start=_PREV_WEEK)

    assert accuracy is not None
    assert [e.name for e in accuracy.podium] == ["a"]


# --- tally -------------------------------------------------------------------


def test_tally_is_copied_onto_matching_rows_without_exposing_a_key() -> None:
    aggs = [_agg(1, points=9), _agg(2, points=6)]
    tally = MedalTally(gold=2, silver=1, bronze=0)

    board = build_board(
        "points",
        aggs,
        viewer_id=2,
        viewer_visibility="public",
        medal_tallies={1: tally},
    )

    assert [r.medals for r in board.rows] == [tally, ZERO_TALLY]


def test_tally_response_dataclasses_expose_no_key_or_user_id() -> None:
    for cls in (BoardRow, PodiumEntry, LastWeek, MedalTally):
        field_names = {f.name for f in dataclasses.fields(cls)}
        assert not field_names & {"key", "user_id"}, cls.__name__


def test_tally_fills_tentative_rows_and_never_changes_rank_or_order() -> None:
    aggs = [
        _agg(1, points=100, puzzles=25, name="qualified"),
        _agg(2, points=30, puzzles=3, name="tentative"),
        _agg(3, points=60, puzzles=22, name="other"),
    ]
    tallies = {2: MedalTally(gold=1, silver=0, bronze=4), 3: MedalTally(gold=9, silver=9, bronze=9)}

    plain = _accuracy(aggs, viewer_id=1)
    tallied = build_board(
        "accuracy", aggs, viewer_id=1, viewer_visibility="public", medal_tallies=tallies
    )

    assert [(r.rank, r.name) for r in tallied.rows] == [(r.rank, r.name) for r in plain.rows]
    by_name = {r.name: r.medals for r in tallied.rows}
    assert by_name["tentative"] == MedalTally(gold=1, silver=0, bronze=4)  # tentative rows too
    assert by_name["qualified"] == ZERO_TALLY  # no entry for user 1: zero, not an error


def test_tally_fold_builds_per_board_maps_with_zero_filled_missing_types() -> None:
    rows = [
        TallyCount("points", 1, Medal.GOLD, 2),
        TallyCount("points", 1, Medal.SILVER, 1),
        TallyCount("points", 2, Medal.BRONZE, 5),
        TallyCount("accuracy", 2, Medal.GOLD, 3),
    ]

    folded = fold_medal_tallies(rows)

    assert folded["points"] == {
        1: MedalTally(gold=2, silver=1, bronze=0),
        2: MedalTally(gold=0, silver=0, bronze=5),
    }
    # User 1 holds Points medals only, so it has no Accuracy entry at all.
    assert folded["accuracy"] == {2: MedalTally(gold=3, silver=0, bronze=0)}
    # Every board key is present, the blunder-check boards (Phase 251) and the Threat Check
    # boards (Phase 282) included.
    assert fold_medal_tallies([]) == {
        "points": {},
        "accuracy": {},
        "blunder_check_points": {},
        "blunder_check_score": {},
        "threat_check_points": {},
        "threat_check_score": {},
        "sparring_points": {},
        "sparring_score": {},
    }


def _ids_by_name(aggs: list[WeeklyAggregate]) -> dict[str, int]:
    return {a.lichess_username or "": a.user_id for a in aggs}


def _shown_ids(board: Board, aggs: list[WeeklyAggregate]) -> list[int]:
    ids = _ids_by_name(aggs)
    return [ids[r.name] for r in board.rows]


@pytest.mark.parametrize("viewer_id", [1, 6, 9, 12, 999])
def test_visible_keys_equals_the_users_behind_the_rows_build_board_shows(viewer_id: int) -> None:
    """Top 5, the viewer's window and the gap slice, plus a viewer with no entry at all."""
    aggs = _ladder(_SLICE_SIZE)
    for kind in ("points", "accuracy"):
        # Every ladder user has 1 puzzle, so Accuracy rows are all tentative: still shown.
        board = build_board(kind, aggs, viewer_id=viewer_id, viewer_visibility="public")
        assert visible_keys(kind, aggs, viewer_id=viewer_id) == _shown_ids(board, aggs)


def test_visible_keys_includes_the_hidden_viewer_but_never_another_hidden_or_guest_user() -> None:
    aggs = [
        _agg(1, points=50),
        _agg(2, points=40, hidden=True),
        _agg(3, points=30, is_guest=True),
        _agg(4, points=20),
        _agg(5, points=10, hidden=True),  # the viewer
    ]

    keys = visible_keys("points", aggs, viewer_id=5)

    assert sorted(keys) == [1, 4, 5]
    board = build_board("points", aggs, viewer_id=5, viewer_visibility="hidden")
    assert keys == _shown_ids(board, aggs)


def test_visible_keys_is_empty_when_nobody_is_on_the_board() -> None:
    assert visible_keys("points", [], viewer_id=1) == []
    # Filler-only users have no Accuracy entry.
    filler_only = [_agg(1, points=10, puzzles=3, non_filler_points=0, non_filler_puzzles=0)]
    assert visible_keys("accuracy", filler_only, viewer_id=1) == []


# --- blunder-check boards (Phase 251, D-14 / D-22 / D-25) --------------------


def _bc(
    user_id: int,
    *,
    scored: int,
    possible: int | None = None,
    windows: int = 1,
    name: str | None = None,
    is_guest: bool = False,
    hidden: bool = False,
) -> WindowAggregate:
    """A weekly blunder-check aggregate; points possible default to twice the points scored."""
    return WindowAggregate(
        user_id=user_id,
        totals=WindowTotals(
            points_scored=scored,
            points_possible=possible if possible is not None else max(2 * scored, 1),
            windows=windows,
        ),
        lichess_username=name if name is not None else f"user{user_id:02d}",
        chess_com_username=None,
        is_guest=is_guest,
        leaderboard_hidden=hidden,
    )


def _bc_points(aggs: list[WindowAggregate], viewer_id: int) -> Board:
    return build_board(
        "blunder_check_points", aggs, viewer_id=viewer_id, viewer_visibility="public"
    )


def _bc_score(aggs: list[WindowAggregate], viewer_id: int) -> Board:
    return build_board("blunder_check_score", aggs, viewer_id=viewer_id, viewer_visibility="public")


def test_bc_board_qualify_constant_is_eighteen_windows() -> None:
    """D-22 pin: three full default sessions of six windows."""
    assert BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS == 18


def test_bc_board_every_board_kind_has_a_spec() -> None:
    """A new LeaderboardBoardKind without a spec would raise KeyError at request time."""
    assert set(BOARD_KINDS) == set(get_args(LeaderboardBoardKind))
    assert BOARD_KINDS == (
        "points",
        "accuracy",
        "blunder_check_points",
        "blunder_check_score",
        "threat_check_points",
        "threat_check_score",
        "sparring_points",
        "sparring_score",
    )
    for kind in BOARD_KINDS:
        assert aggregates_for_board(kind, [], [], [], []) == []


def test_bc_board_points_ranks_by_points_scored_and_is_never_tentative() -> None:
    aggs = [
        _bc(1, scored=10, windows=2),
        _bc(2, scored=30, windows=6),
        _bc(3, scored=20, windows=3),
    ]

    board = _bc_points(aggs, viewer_id=1)

    assert [(r.rank, r.name, r.value, r.puzzles, r.tentative) for r in board.rows] == [
        (1, "user02", 30, 6, False),
        (2, "user03", 20, 3, False),
        (3, "user01", 10, 2, False),
    ]
    assert board.viewer is not None
    assert (board.viewer.rank, board.viewer.puzzles_to_qualify) == (3, 0)


def test_bc_board_points_tie_shares_a_rank_and_orders_by_windows_then_name() -> None:
    """Mirrors the puzzle Points rule: equal value shares a rank, display order windows desc."""
    aggs = [
        _bc(1, scored=20, windows=2, name="zed"),
        _bc(2, scored=20, windows=5, name="amy"),
        _bc(3, scored=20, windows=2, name="bob"),
        _bc(4, scored=10, windows=1, name="cat"),
    ]

    board = _bc_points(aggs, viewer_id=4)

    assert [(r.rank, r.name) for r in board.rows] == [
        (1, "amy"),
        (1, "bob"),
        (1, "zed"),
        (4, "cat"),
    ]


def test_bc_board_score_floors_the_percent() -> None:
    """floor(100 * 10 / 15) = 66, never rounded up to 67."""
    board = _bc_score(
        [_bc(1, scored=10, possible=15, windows=BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS)],
        viewer_id=1,
    )

    assert [(r.value, r.puzzles) for r in board.rows] == [
        (66, BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS)
    ]


def test_bc_board_score_tentative_below_eighteen_windows_is_unranked_below_qualified() -> None:
    qualified = _bc(1, scored=50, possible=100, windows=BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS)
    tentative = _bc(2, scored=10, possible=10, windows=BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS - 1)

    board = _bc_score([tentative, qualified], viewer_id=2)

    # 100% over 17 windows does not outrank 50% over 18: the unranked entry lists below.
    assert [(r.rank, r.name, r.value, r.tentative) for r in board.rows] == [
        (1, "user01", 50, False),
        (None, "user02", 100, True),
    ]
    assert board.viewer is not None
    assert board.viewer.rank is None
    assert board.viewer.tentative is True
    assert board.viewer.puzzles_to_qualify == 1


def test_bc_board_score_exactly_eighteen_windows_is_ranked() -> None:
    board = _bc_score(
        [_bc(1, scored=5, possible=10, windows=BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS)],
        viewer_id=1,
    )

    assert [(r.rank, r.tentative) for r in board.rows] == [(1, False)]
    assert board.viewer is not None
    assert board.viewer.puzzles_to_qualify == 0


def test_bc_board_score_equal_percent_ranks_the_player_with_more_windows_higher() -> None:
    aggs = [
        _bc(1, scored=9, possible=18, windows=18, name="few"),
        _bc(2, scored=10, possible=20, windows=20, name="many"),
        _bc(3, scored=10, possible=20, windows=20, name="many2"),
    ]

    board = _bc_score(aggs, viewer_id=1)

    assert [(r.rank, r.name) for r in board.rows] == [(1, "many"), (1, "many2"), (3, "few")]


def test_bc_board_score_has_no_entry_when_no_points_were_possible() -> None:
    aggs = [_bc(1, scored=0, possible=0, windows=18)]

    assert _bc_score(aggs, viewer_id=1).rows == ()
    assert visible_keys("blunder_check_score", aggs, viewer_id=1) == []
    assert score_percent(0, 0) is None


def test_bc_board_guest_and_hidden_users_never_shift_another_viewers_rows() -> None:
    aggs = [
        _bc(1, scored=10, name="visible"),
        _bc(2, scored=99, name="ghost", is_guest=True),
        _bc(3, scored=98, name="optout", hidden=True),
        _bc(4, scored=5, name="viewer"),
    ]

    board = _bc_points(aggs, viewer_id=4)

    assert [(r.rank, r.name) for r in board.rows] == [(1, "visible"), (2, "viewer")]
    assert visible_keys("blunder_check_points", aggs, viewer_id=4) == [1, 4]


def test_bc_board_guest_and_hidden_viewers_get_a_private_row_ranked_among_visible() -> None:
    aggs = [
        _bc(1, scored=10, name="visible"),
        _bc(2, scored=30, name="guest", is_guest=True),
        _bc(3, scored=20, name="optout", hidden=True),
    ]

    for viewer_id, visibility in ((2, "guest"), (3, "hidden")):
        board = build_board(
            "blunder_check_points", aggs, viewer_id=viewer_id, viewer_visibility=visibility
        )
        mine = [r for r in board.rows if r.is_viewer]
        assert [(r.rank, r.visibility) for r in mine] == [(1, visibility)]
        # The other private user stays invisible to this viewer.
        assert len(board.rows) == 2


def test_bc_board_has_no_rank_without_session() -> None:
    """The blunder-check score screen links to the boards instead of a session delta (D-24)."""
    aggs = [_bc(1, scored=10), _bc(2, scored=5)]

    board = build_board(
        "blunder_check_points",
        aggs,
        viewer_id=1,
        viewer_visibility="public",
        session_contribution=SolveTotals(
            points=3, puzzles=1, non_filler_points=3, non_filler_puzzles=1
        ),
    )

    assert board.viewer is not None
    assert board.viewer.rank == 1
    assert board.viewer.rank_without_session is None


def test_bc_board_a_puzzle_board_ignores_blunder_check_totals() -> None:
    """A spec only reads totals of its own mode, so a mode mix-up yields no entry."""
    board = build_board("points", [_bc(1, scored=10)], viewer_id=1, viewer_visibility="public")

    assert board.rows == ()


def test_bc_board_final_standings_use_the_live_ranking_and_skip_tentative_score_entries() -> None:
    aggs = [
        _bc(1, scored=40, possible=80, windows=18, name="gold"),
        _bc(2, scored=30, possible=40, windows=17, name="tentative"),
        _bc(3, scored=100, possible=100, windows=18, name="ghost", is_guest=True),
    ]

    score = final_standings("blunder_check_score", aggs)
    points = final_standings("blunder_check_points", aggs)

    assert [(s.user_id, s.final_rank, s.value, s.puzzles, s.medal) for s in score] == [
        (1, 1, 50, 18, Medal.GOLD)
    ]
    assert [(s.user_id, s.final_rank, s.value, s.puzzles, s.medal) for s in points] == [
        (1, 1, 40, 18, Medal.GOLD),
        (2, 2, 30, 17, Medal.SILVER),
    ]


def test_bc_board_build_leaderboard_returns_all_four_boards() -> None:
    week_start, week_end = week_window(datetime.datetime(2031, 1, 8, 12, 0, tzinfo=UTC))

    result = build_leaderboard(
        [_agg(1, points=12, puzzles=4)],
        viewer_id=1,
        viewer_visibility="public",
        week_start=week_start,
        week_end=week_end,
        now_utc=datetime.datetime(2031, 1, 8, 12, 0, tzinfo=UTC),
        bc_aggregates=[_bc(1, scored=9, possible=12, windows=2)],
    )

    assert [r.value for r in result.points.rows] == [12]
    assert [r.value for r in result.blunder_check_points.rows] == [9]
    # 2 windows is below the Score % cutoff: listed but unranked.
    assert [(r.value, r.rank, r.tentative) for r in result.blunder_check_score.rows] == [
        (75, None, True)
    ]


def test_bc_board_tally_fold_keeps_blunder_check_medals_off_the_puzzle_boards() -> None:
    """D-23: a blunder-check medal is tallied on its own board key only."""
    folded = fold_medal_tallies(
        [
            TallyCount("blunder_check_points", 1, Medal.GOLD, 2),
            TallyCount("points", 1, Medal.SILVER, 1),
        ]
    )

    assert folded["blunder_check_points"] == {1: MedalTally(gold=2, silver=0, bronze=0)}
    assert folded["points"] == {1: MedalTally(gold=0, silver=1, bronze=0)}
    assert folded["accuracy"] == {}
    assert folded["blunder_check_score"] == {}


# ---------------------------------------------------------------------------
# Phase 282 (D-05, D-28, AC-8): the two Threat Check boards
# ---------------------------------------------------------------------------

_TC_TWIN: dict[LeaderboardBoardKind, LeaderboardBoardKind] = {
    "threat_check_points": "blunder_check_points",
    "threat_check_score": "blunder_check_score",
}


def test_tc_board_qualify_constant_is_eighteen_windows() -> None:
    """D-05 pin: 18 sequences, six sessions at the default size of 3."""
    assert THREAT_CHECK_SCORE_QUALIFY_MIN_WINDOWS == 18


@pytest.mark.parametrize("kind", list(_TC_TWIN))
def test_tc_board_ranks_exactly_as_its_blunder_check_twin(kind: LeaderboardBoardKind) -> None:
    """D-28 "as Blunder Check": ties by count then name, guests and opted-out users hidden,
    the tentative band below 18 windows. One week of mixed entries, both boards built from it."""
    aggs = [
        _bc(1, scored=20, possible=40, windows=20, name="zed"),
        _bc(2, scored=20, possible=40, windows=25, name="amy"),
        _bc(3, scored=20, possible=40, windows=20, name="bob"),
        _bc(4, scored=30, possible=30, windows=17, name="new"),
        _bc(5, scored=99, possible=99, windows=30, name="ghost", is_guest=True),
        _bc(6, scored=98, possible=98, windows=30, name="optout", hidden=True),
    ]
    for viewer_id in (1, 4, 5, 6):
        ours = build_board(kind, aggs, viewer_id=viewer_id, viewer_visibility="public")
        twin = build_board(_TC_TWIN[kind], aggs, viewer_id=viewer_id, viewer_visibility="public")
        assert ours == twin
    names = [
        row.name for row in build_board(kind, aggs, viewer_id=1, viewer_visibility="public").rows
    ]
    assert "ghost" not in names and "optout" not in names


def test_tc_board_points_ranks_by_points_and_is_never_tentative() -> None:
    aggs = [_bc(1, scored=4, windows=3), _bc(2, scored=9, windows=3), _bc(3, scored=9, windows=6)]

    board = build_board("threat_check_points", aggs, viewer_id=1, viewer_visibility="public")

    assert [(r.rank, r.name, r.value, r.puzzles, r.tentative) for r in board.rows] == [
        (1, "user03", 9, 6, False),
        (1, "user02", 9, 3, False),
        (3, "user01", 4, 3, False),
    ]


def test_tc_board_score_is_tentative_below_eighteen_windows() -> None:
    qualified = _bc(1, scored=50, possible=100, windows=THREAT_CHECK_SCORE_QUALIFY_MIN_WINDOWS)
    tentative = _bc(2, scored=10, possible=10, windows=THREAT_CHECK_SCORE_QUALIFY_MIN_WINDOWS - 3)

    board = build_board(
        "threat_check_score", [tentative, qualified], viewer_id=2, viewer_visibility="public"
    )

    assert [(r.rank, r.name, r.value, r.tentative) for r in board.rows] == [
        (1, "user01", 50, False),
        (None, "user02", 100, True),
    ]
    assert board.viewer is not None and board.viewer.puzzles_to_qualify == 3


def test_each_windowed_mode_reads_its_own_aggregates() -> None:
    """A blunder-check week never shows on a Threat Check board, and the other way round."""
    week_start = datetime.datetime(2026, 12, 7, tzinfo=datetime.UTC)
    week_end = week_start + datetime.timedelta(days=7)
    board = build_leaderboard(
        [],
        viewer_id=9,
        viewer_visibility="public",
        week_start=week_start,
        week_end=week_end,
        now_utc=week_start,
        bc_aggregates=[_bc(1, scored=7, name="blunders")],
        tc_aggregates=[_bc(2, scored=5, name="threats")],
    )

    assert [r.name for r in board.blunder_check_points.rows] == ["blunders"]
    assert [r.name for r in board.threat_check_points.rows] == ["threats"]
    assert [(r.name, r.value) for r in board.threat_check_score.rows] == [("threats", 50)]
    assert board.points.rows == ()
