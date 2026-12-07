"""Tests for tactic per-slot suppression and independent depth/orientation in
library_repository.py.

Covers the five scenarios from the plan:
(a) family+depth filter: allowed slot nulled when out of depth range
(b) depth-only filter: restricts rows, nulls out-of-range slots
(c) orientation-only filter: restricts rows, nulls the opposite slot
(d) default state: returns ALL flaws (including non-tactic) with both slots populated
(e) regression guard: default state is non-restrictive

All tests use the rollback-scoped db_session fixture so they do not reset the dev DB.
"""

from typing import Literal, cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.game import Game as GameModel
from app.models.game_flaw import GameFlaw
from app.models.game_position import GamePosition
from app.repositories.library_repository import (
    FLAW_SEVERITY_FILTER_VALUES,
    _TACTIC_DEPTH_FULL_MAX,
    _TACTIC_DEPTH_FULL_MIN,
    FlawSeverityFilter,
    _build_flaw_item,
    query_filtered_games,
    query_flaws,
    tactic_slot_visible,
)

from app.schemas.library import FlawListItem
from app.services.blunder_check_rules import FACEPALM_LIBRARY_LAMBDA, FACEPALM_STATS_MIN
from tests.facepalm_seed import SEED_FACEPALM_MARGIN, SEED_FACEPALM_TOLERANCE, facepalm_fact_columns

# TacticMotifInt values used in tests (must match FAMILY_TO_MOTIF_INTS).
# FORK = 1, DISCOVERED_ATTACK = 6
_FORK_INT = 1
_DISCOVERED_ATTACK_INT = 6


# ---------------------------------------------------------------------------
# Unit tests for tactic_slot_visible (pure Python, no DB)
# ---------------------------------------------------------------------------


class TestTacticSlotVisible:
    """Pure unit tests for tactic_slot_visible — no DB required."""

    def test_confidence_below_threshold_returns_false(self) -> None:
        """A slot with confidence < 70 is not visible regardless of other controls."""
        assert not tactic_slot_visible(
            _FORK_INT,
            69,
            0,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_none_confidence_returns_false(self) -> None:
        assert not tactic_slot_visible(
            _FORK_INT,
            None,
            0,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_missed_slot_excluded_when_orientation_allowed(self) -> None:
        """orientation='allowed' excludes the missed slot."""
        assert not tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="allowed",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_allowed_slot_excluded_when_orientation_missed(self) -> None:
        """orientation='missed' excludes the allowed slot."""
        assert not tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="allowed",
            tactic_families=[],
            tactic_orientation="missed",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_either_includes_both_slots(self) -> None:
        """orientation='either' includes both missed and allowed slots."""
        assert tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )
        assert tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="allowed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_family_mismatch_returns_false(self) -> None:
        """A fork slot is not visible when only 'pin' family is selected."""
        assert not tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="missed",
            tactic_families=["pin"],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_family_match_returns_true(self) -> None:
        """A fork slot IS visible when 'fork' family is selected."""
        assert tactic_slot_visible(
            _FORK_INT,
            90,
            0,
            orientation_kind="missed",
            tactic_families=["fork"],
            tactic_orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

    def test_missed_depth_no_offset(self) -> None:
        """Missed slot depth uses no offset (raw depth is compared directly)."""
        # Depth 2, range {0, 1} -> missed raw 2 is out of range.
        assert not tactic_slot_visible(
            _FORK_INT,
            90,
            2,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=0,
            max_tactic_depth=1,
        )
        # Depth 1, range {0, 1} -> in range.
        assert tactic_slot_visible(
            _FORK_INT,
            90,
            1,
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=0,
            max_tactic_depth=1,
        )

    @pytest.mark.parametrize(
        ("depth", "visible"),
        [(0, True), (1, True), (2, False)],
    )
    def test_allowed_depth_no_offset(self, depth: int, visible: bool) -> None:
        """Allowed slot depth is compared as stored, exactly like missed (Phase 277 D-04).

        Range {0, 1} ("Low: 1-2" on screen): stored 0 and 1 are in, stored 2 is out.
        Until Phase 277 the allowed slot was shifted by +1, so stored 1 fell out of
        this range while its badge read "2".
        """

        def slot(kind: Literal["missed", "allowed"]) -> bool:
            return tactic_slot_visible(
                _FORK_INT,
                90,
                depth,
                orientation_kind=kind,
                tactic_families=[],
                tactic_orientation="either",
                min_tactic_depth=0,
                max_tactic_depth=1,
            )

        assert slot("allowed") is visible
        assert slot("allowed") == slot("missed")

    def test_full_range_bounds_treat_as_no_depth_filter(self) -> None:
        """Full-range bounds (_TACTIC_DEPTH_FULL_MIN / _TACTIC_DEPTH_FULL_MAX) are treated
        as no depth filter — even a very deep tactic passes."""
        assert tactic_slot_visible(
            _FORK_INT,
            90,
            11,  # max raw depth
            orientation_kind="missed",
            tactic_families=[],
            tactic_orientation="either",
            min_tactic_depth=_TACTIC_DEPTH_FULL_MIN,
            max_tactic_depth=_TACTIC_DEPTH_FULL_MAX,
        )

    def test_top_of_range_is_open_ended(self) -> None:
        """Regression: the slider's top value means "this deep or deeper".

        A mate at stored depth 11 and a truncated mate at its
        mate-distance depth (16 for a mate in 9) used to fall outside the full range as
        soon as a family or a min bound activated the depth check.
        """
        for depth in (11, 16):
            assert tactic_slot_visible(
                _FORK_INT,
                90,
                depth,
                orientation_kind="allowed",
                tactic_families=["fork"],
                tactic_orientation="either",
                min_tactic_depth=_TACTIC_DEPTH_FULL_MIN,
                max_tactic_depth=_TACTIC_DEPTH_FULL_MAX,
            )
            # The "High" preset [6, 11] keeps the deep tail too.
            assert tactic_slot_visible(
                _FORK_INT,
                90,
                depth,
                orientation_kind="allowed",
                tactic_families=[],
                tactic_orientation="either",
                min_tactic_depth=6,
                max_tactic_depth=_TACTIC_DEPTH_FULL_MAX,
            )

    def test_default_controls_shows_everything(self) -> None:
        """With all defaults (no families, either, no bounds) every confident slot passes."""
        for motif in (_FORK_INT, _DISCOVERED_ATTACK_INT):
            for orientation_kind in ("missed", "allowed"):
                assert tactic_slot_visible(
                    motif,
                    70,  # exactly at threshold
                    0,
                    orientation_kind=orientation_kind,  # type: ignore[arg-type]
                    tactic_families=[],
                    tactic_orientation="either",
                    min_tactic_depth=None,
                    max_tactic_depth=None,
                )


# ---------------------------------------------------------------------------
# DB-backed integration tests for query_flaws per-slot suppression
# ---------------------------------------------------------------------------


async def _seed_tactic_flaw(
    session: AsyncSession,
    *,
    user_id: int,
    game_id: int,
    ply: int,
    missed_motif: int | None = None,
    missed_conf: int | None = None,
    missed_depth: int | None = None,
    allowed_motif: int | None = None,
    allowed_conf: int | None = None,
    allowed_depth: int | None = None,
    severity: int = 2,
    facepalm_target: float | None = None,
) -> None:
    """Insert a GameFlaw row with tactic fields for testing.

    `facepalm_target` seeds FACTS whose library-lambda expression equals it (D-01): readers
    compute the score at query time, so a stored score would never be read.
    """
    from app.models.game_flaw import GameFlaw

    flaw = GameFlaw(
        user_id=user_id,
        game_id=game_id,
        ply=ply,
        severity=severity,
        phase=1,  # middlegame
        is_miss=False,
        is_lucky=False,
        is_reversed=False,
        is_squandered=False,
        fen="",
        missed_tactic_motif=missed_motif,
        missed_tactic_confidence=missed_conf,
        missed_tactic_depth=missed_depth,
        allowed_tactic_motif=allowed_motif,
        allowed_tactic_confidence=allowed_conf,
        allowed_tactic_depth=allowed_depth,
        **facepalm_fact_columns(facepalm_target, lam=FACEPALM_LIBRARY_LAMBDA),
    )
    session.add(flaw)
    await session.flush()


async def _seed_non_tactic_flaw(
    session: AsyncSession,
    *,
    user_id: int,
    game_id: int,
    ply: int,
    severity: int = 2,
    facepalm_target: float | None = None,
) -> None:
    """Insert a plain (non-tactic) GameFlaw row (facts seeded from `facepalm_target`, D-01)."""
    from app.models.game_flaw import GameFlaw

    flaw = GameFlaw(
        user_id=user_id,
        game_id=game_id,
        ply=ply,
        severity=severity,
        phase=1,
        is_miss=False,
        is_lucky=False,
        is_reversed=False,
        is_squandered=False,
        fen="",
        missed_tactic_motif=None,
        missed_tactic_confidence=None,
        missed_tactic_depth=None,
        allowed_tactic_motif=None,
        allowed_tactic_confidence=None,
        allowed_tactic_depth=None,
        **facepalm_fact_columns(facepalm_target, lam=FACEPALM_LIBRARY_LAMBDA),
    )
    session.add(flaw)
    await session.flush()


async def _seed_game_with_flaw(
    session: AsyncSession,
    *,
    user_id: int,
) -> GameModel:
    """Seed a minimal analyzed game. Returns the Game ORM object."""
    import datetime
    import uuid

    game = GameModel(
        user_id=user_id,
        platform="lichess",
        platform_game_id=str(uuid.uuid4()),
        platform_url="https://lichess.org/test",
        pgn="1. e4 e5 *",
        result="1-0",
        user_color="white",
        time_control_str="600+0",
        time_control_bucket="blitz",
        time_control_seconds=600,
        base_time_seconds=600,
        increment_seconds=0.0,
        rated=True,
        is_computer_game=False,
        ply_count=10,
        white_blunders=1,
        played_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
        full_evals_completed_at=datetime.datetime(2026, 1, 1, tzinfo=datetime.timezone.utc),
    )
    session.add(game)
    await session.flush()
    return game


class TestQueryFlawsPerSlotSuppression:
    """Integration tests for query_flaws per-slot suppression.

    Each test seeds unique user_id values to avoid cross-test leakage within the
    single rollback transaction. The db_session fixture rolls back the transaction
    after each test so no manual cleanup is needed.
    """

    @pytest.mark.asyncio
    async def test_family_and_depth_filter_nulls_out_of_range_allowed_slot(
        self, db_session: object
    ) -> None:
        """Scenario (a): missed-fork@depth1 + allowed-discovered-attack@depth12.

        Filter: depth {1,2}, family=fork, orientation=either.
        Expected: row returned, missed_* populated (fork, depth1 in range),
        allowed_* NULLED (discovered_attack at stored depth 11: out of range AND wrong
        family).
        """
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        uid = 88801
        await ensure_test_user(session, uid)
        game = await _seed_game_with_flaw(session, user_id=uid)
        gid: int = game.id

        # missed fork at stored depth 1 (in [1,2])
        # allowed discovered_attack at stored depth 11 (out of [1,2]; also wrong family)
        await _seed_tactic_flaw(
            session,
            user_id=uid,
            game_id=gid,
            ply=2,
            missed_motif=_FORK_INT,
            missed_conf=80,
            missed_depth=1,
            allowed_motif=_DISCOVERED_ATTACK_INT,
            allowed_conf=80,
            allowed_depth=11,
        )

        items, count = await query_flaws(
            session,
            user_id=uid,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            tactic_families=["fork"],
            orientation="either",
            min_tactic_depth=1,
            max_tactic_depth=2,
        )
        assert count == 1
        item = items[0]
        # missed fork at depth 1 passes: family=fork, stored depth=1, in [1,2]
        assert item.missed_tactic_motif == "fork"
        assert item.missed_tactic_confidence == 80
        assert item.missed_tactic_depth == 1
        # allowed slot: wrong family (discovered_attack) AND depth out of range → nulled
        assert item.allowed_tactic_motif is None
        assert item.allowed_tactic_confidence is None
        assert item.allowed_tactic_depth is None

    @pytest.mark.asyncio
    async def test_depth_only_filter_restricts_rows_and_nulls_out_of_range(
        self, db_session: object
    ) -> None:
        """Scenario (b): depth-only filter (Low {0,1}) without any family selection.

        Expects: non-tactic flaw EXCLUDED (no tactic slot to match the depth clause),
        in-range tactic included with out-of-range allowed slot nulled.
        """
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        uid = 88802
        await ensure_test_user(session, uid)

        game_tactic = await _seed_game_with_flaw(session, user_id=uid)
        gid_t: int = game_tactic.id

        game_non_tactic = await _seed_game_with_flaw(session, user_id=uid)
        gid_nt: int = game_non_tactic.id

        # Tactic game: missed fork at depth 0 (in [0,1]) and allowed fork at depth 2
        # (out of [0,1]).
        await _seed_tactic_flaw(
            session,
            user_id=uid,
            game_id=gid_t,
            ply=2,
            missed_motif=_FORK_INT,
            missed_conf=80,
            missed_depth=0,
            allowed_motif=_FORK_INT,
            allowed_conf=80,
            allowed_depth=2,  # out of [0,1]
        )

        # Non-tactic game: plain flaw with no tactic motifs.
        await _seed_non_tactic_flaw(session, user_id=uid, game_id=gid_nt, ply=4)

        items, count = await query_flaws(
            session,
            user_id=uid,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            tactic_families=[],
            orientation="either",
            min_tactic_depth=_TACTIC_DEPTH_FULL_MIN,
            max_tactic_depth=1,  # Low preset max; only _TACTIC_DEPTH_FULL_MIN check matters
        )
        # Only the tactic flaw that has at least one in-range slot should appear.
        # The non-tactic flaw has no slot to satisfy the depth clause → excluded.
        returned_game_ids = {it.game_id for it in items}
        assert gid_t in returned_game_ids
        assert gid_nt not in returned_game_ids

        tactic_item = next(it for it in items if it.game_id == gid_t)
        # missed depth 0 in [0,1]: populated
        assert tactic_item.missed_tactic_motif is not None
        assert tactic_item.missed_tactic_depth == 0
        # allowed depth 2 → anchored 3, out of [0,1]: nulled
        assert tactic_item.allowed_tactic_motif is None
        assert tactic_item.allowed_tactic_depth is None

    @pytest.mark.asyncio
    async def test_orientation_only_filter_restricts_rows_and_nulls_opposite_slot(
        self, db_session: object
    ) -> None:
        """Scenario (c): orientation-only filter (orientation='missed') without family.

        A flaw with ONLY an allowed slot (no missed) should be excluded.
        A flaw with a missed slot should be included with the allowed slot nulled.
        """
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        uid = 88803
        await ensure_test_user(session, uid)

        game_missed = await _seed_game_with_flaw(session, user_id=uid)
        gid_m: int = game_missed.id

        game_allowed_only = await _seed_game_with_flaw(session, user_id=uid)
        gid_a: int = game_allowed_only.id

        # Game with missed slot only.
        await _seed_tactic_flaw(
            session,
            user_id=uid,
            game_id=gid_m,
            ply=2,
            missed_motif=_FORK_INT,
            missed_conf=80,
            missed_depth=0,
            allowed_motif=_FORK_INT,  # also has allowed but filter will null it
            allowed_conf=80,
            allowed_depth=0,
        )

        # Game with allowed-only slot (no missed).
        await _seed_tactic_flaw(
            session,
            user_id=uid,
            game_id=gid_a,
            ply=4,
            missed_motif=None,
            missed_conf=None,
            missed_depth=None,
            allowed_motif=_FORK_INT,
            allowed_conf=80,
            allowed_depth=0,
        )

        items, count = await query_flaws(
            session,
            user_id=uid,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            tactic_families=[],
            orientation="missed",  # missed orientation only
            min_tactic_depth=None,
            max_tactic_depth=None,
        )
        returned_game_ids = {it.game_id for it in items}
        # Game with missed slot: included.
        assert gid_m in returned_game_ids
        # Game with only allowed slot: excluded (no missed slot to match).
        assert gid_a not in returned_game_ids

        missed_item = next(it for it in items if it.game_id == gid_m)
        # missed slot populated
        assert missed_item.missed_tactic_motif is not None
        # allowed slot nulled (orientation='missed' excludes it)
        assert missed_item.allowed_tactic_motif is None
        assert missed_item.allowed_tactic_depth is None

    @pytest.mark.asyncio
    async def test_default_state_returns_all_flaws_both_slots_populated(
        self, db_session: object
    ) -> None:
        """Scenario (d)+(e): default controls return ALL flaws (incl. non-tactic)
        with BOTH tactic slots populated when confident.

        This is the regression guard: the refactor must NOT make the default
        state restrictive.
        """
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        uid = 88804
        await ensure_test_user(session, uid)

        game_tactic = await _seed_game_with_flaw(session, user_id=uid)
        gid_t: int = game_tactic.id

        game_non_tactic = await _seed_game_with_flaw(session, user_id=uid)
        gid_nt: int = game_non_tactic.id

        await _seed_tactic_flaw(
            session,
            user_id=uid,
            game_id=gid_t,
            ply=2,
            missed_motif=_FORK_INT,
            missed_conf=80,
            missed_depth=1,
            allowed_motif=_DISCOVERED_ATTACK_INT,
            allowed_conf=75,
            allowed_depth=3,
        )
        await _seed_non_tactic_flaw(session, user_id=uid, game_id=gid_nt, ply=4)

        # Default state: no tactic controls active
        items, count = await query_flaws(
            session,
            user_id=uid,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            tactic_families=None,  # no family filter
            orientation="either",  # default
            min_tactic_depth=None,  # no depth filter
            max_tactic_depth=None,
        )
        # Both flaws must appear.
        assert count == 2
        returned_game_ids = {it.game_id for it in items}
        assert gid_t in returned_game_ids
        assert gid_nt in returned_game_ids

        tactic_item = next(it for it in items if it.game_id == gid_t)
        # Both slots populated (both confident, no filter to suppress them).
        assert tactic_item.missed_tactic_motif == "fork"
        assert tactic_item.allowed_tactic_motif == "discovered-attack"
        assert tactic_item.missed_tactic_depth == 1
        assert tactic_item.allowed_tactic_depth == 3

        non_tactic_item = next(it for it in items if it.game_id == gid_nt)
        # Non-tactic flaw: both tactic slots are None (no motif in DB).
        assert non_tactic_item.missed_tactic_motif is None
        assert non_tactic_item.allowed_tactic_motif is None


# ---------------------------------------------------------------------------
# Unit tests for _build_flaw_item clock/move-time suppression (no DB needed)
# ---------------------------------------------------------------------------


def _make_flaw(
    game_id: int = 1,
    ply: int = 4,
    severity: int = 2,  # 2 = blunder
) -> GameFlaw:
    """Build a minimal GameFlaw ORM object for pure unit testing (no DB flush)."""
    flaw = GameFlaw()
    flaw.game_id = game_id
    flaw.user_id = 1
    flaw.ply = ply
    flaw.severity = severity
    flaw.phase = 1
    flaw.is_miss = False
    flaw.is_lucky = False
    flaw.is_reversed = False
    flaw.is_squandered = False
    flaw.tempo = None
    flaw.fen = "rnbqkbnr/pppppppp/8/8/4P3/8/PPPP1PPP/RNBQKBNR b KQkq - 0 1"
    flaw.allowed_tactic_motif = None
    flaw.allowed_tactic_confidence = None
    flaw.allowed_tactic_depth = None
    flaw.missed_tactic_motif = None
    flaw.missed_tactic_confidence = None
    flaw.missed_tactic_depth = None
    return flaw


def _make_flaw_game(
    time_control_str: str | None = None,
    base_time_seconds: int | None = None,
) -> GameModel:
    """Build a minimal Game ORM object for _build_flaw_item unit testing (no DB flush)."""
    game = GameModel()
    game.user_color = "white"
    game.result = "1-0"
    game.time_control_str = time_control_str
    game.base_time_seconds = base_time_seconds
    game.increment_seconds = 0.0
    game.time_control_bucket = "classical"
    game.platform = "chess.com"
    game.platform_url = "https://www.chess.com/game/live/1"
    game.white_username = "alice"
    game.black_username = "bob"
    game.white_rating = 1500
    game.black_rating = 1500
    game.played_at = None
    game.ply_count = 10
    game.termination = "resignation"
    return game


def _make_flaw_pos(
    ply: int,
    clock_seconds: float | None = None,
    eval_cp: int | None = None,
    eval_mate: int | None = None,
    move_san: str | None = "Nf3",
    best_move: str | None = None,
) -> GamePosition:
    """Build a minimal GamePosition ORM object for _build_flaw_item unit testing."""
    pos = GamePosition()
    pos.ply = ply
    pos.clock_seconds = clock_seconds
    pos.eval_cp = eval_cp
    pos.eval_mate = eval_mate
    pos.move_san = move_san
    pos.best_move = best_move
    pos.full_hash = 0
    pos.white_hash = 0
    pos.black_hash = 0
    return pos


class TestBuildFlawItemClockSuppression:
    """Pure unit tests for _build_flaw_item clock/move-time suppression.

    No DB required — objects are constructed in memory using the same pattern
    as the eval-chart service tests. The suppression is display-only: storage
    (game_positions.clock_seconds) is untouched.
    """

    def test_daily_game_suppresses_clock_and_move_seconds(self) -> None:
        """A chess.com daily game (time_control_str='1/86400') yields
        clock_seconds=None and move_seconds=None in FlawListItem, even when
        pos_at and pos_two_before carry clock_seconds values.
        """
        flaw = _make_flaw(ply=4)
        game = _make_flaw_game(time_control_str="1/86400", base_time_seconds=None)
        pos_at = _make_flaw_pos(ply=4, clock_seconds=1008.0, eval_cp=-50)
        pos_before = _make_flaw_pos(ply=3, clock_seconds=90.0, eval_cp=50)
        pos_two_before = _make_flaw_pos(ply=2, clock_seconds=21.3, eval_cp=50)

        item = _build_flaw_item(
            flaw,
            game,
            pos_at,
            pos_before,
            pos_two_before,
            reply_move=None,
            facepalm_score=None,
            facepalm_type=None,
            type_line=None,
            tactic_families=[],
            orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

        assert item.clock_seconds is None, (
            "Daily game must suppress clock_seconds regardless of stored value"
        )
        assert item.move_seconds is None, (
            "Daily game must suppress move_seconds regardless of stored clocks"
        )

    def test_classical_game_preserves_clock_seconds(self) -> None:
        """A classical game (time_control_str='1800') with pos_at.clock_seconds
        set still surfaces non-null clock_seconds in FlawListItem.
        """
        flaw = _make_flaw(ply=4)
        game = _make_flaw_game(time_control_str="1800", base_time_seconds=1800)
        pos_at = _make_flaw_pos(ply=4, clock_seconds=1750.0, eval_cp=-50)
        pos_before = _make_flaw_pos(ply=3, clock_seconds=1760.0, eval_cp=50)
        pos_two_before = _make_flaw_pos(ply=2, clock_seconds=1790.0, eval_cp=50)

        item = _build_flaw_item(
            flaw,
            game,
            pos_at,
            pos_before,
            pos_two_before,
            reply_move=None,
            facepalm_score=None,
            facepalm_type=None,
            type_line=None,
            tactic_families=[],
            orientation="either",
            min_tactic_depth=None,
            max_tactic_depth=None,
        )

        assert item.clock_seconds == 1750.0, "Classical game must preserve clock_seconds"
        # move_seconds: prev_same_side (pos_two_before) - clock_after + increment
        # = 1790.0 - 1750.0 + 0.0 = 40.0
        assert item.move_seconds == 40.0, "Classical game must compute move_seconds from clock data"


# ---------------------------------------------------------------------------
# Facepalm score chip on the Flaws list (Phase 253; the range filter is gone, Phase 260 D-13)
# ---------------------------------------------------------------------------

_FP_USER_ID = 25301
_FP_SEVERITY_MISTAKE = 1
_FP_OPPONENT_SCORE = 0.95
# Seeded user blunder TARGET scores spread over the whole scale, the middle two straddling the
# 70% stats cut at plus and minus SEED_FACEPALM_MARGIN (REAL inputs cannot hit an exact
# decimal, so a target exactly on a cut would be a coin flip). A target of exactly 1.0 is
# unreachable by facts.
_FP_BAND_TARGETS: tuple[float, ...] = (
    0.27,
    0.30 - SEED_FACEPALM_MARGIN,
    0.30 + SEED_FACEPALM_MARGIN,
    0.70 - SEED_FACEPALM_MARGIN,
    0.70 + SEED_FACEPALM_MARGIN,
    0.99,
)


class TestQueryFlawsPostMoveBoard:
    """query_flaws carries what the Flaw card draws: the board after the flaw, the played
    move as UCI and the opponent's reply (Phase 277 D-05, AC-2)."""

    # After 1. e4 c5: the placement game_flaws.fen stores for a flaw at ply 2.
    _FEN_BEFORE = "rnbqkbnr/pp1ppppp/8/2p5/4P3/8/PPPP1PPP/RNBQKBNR"
    _FEN_AFTER_NF3 = "rnbqkbnr/pp1ppppp/8/2p5/4P3/5N2/PPPP1PPP/RNBQKB1R"

    async def _seed(
        self,
        session: AsyncSession,
        *,
        user_id: int,
        move_san: str | None,
        reply: str | None,
        with_reply_row: bool = True,
        reply_pv: str | None = None,
    ) -> None:
        from tests.conftest import ensure_test_user

        await ensure_test_user(session, user_id)
        game = await _seed_game_with_flaw(session, user_id=user_id)
        flaw = GameFlaw(
            user_id=user_id,
            game_id=game.id,
            ply=2,
            severity=2,
            phase=1,
            is_miss=False,
            is_lucky=False,
            is_reversed=False,
            is_squandered=False,
            fen=self._FEN_BEFORE,
        )
        session.add(flaw)
        # best_move of a row = the best move FROM the position its move was played in:
        # ply 2 holds the should-have-played move, ply 3 the opponent's reply.
        rows = [(2, move_san, "d2d4")]
        if with_reply_row:
            rows.append((3, "Nc6", reply))
        for ply, san, best in rows:
            session.add(
                GamePosition(
                    game_id=game.id,
                    user_id=user_id,
                    ply=ply,
                    full_hash=hash(f"{game.id}-{ply}"),
                    white_hash=hash(f"w-{game.id}-{ply}"),
                    black_hash=hash(f"b-{game.id}-{ply}"),
                    move_san=san,
                    best_move=best,
                    pv=reply_pv if ply == 3 else None,
                )
            )
        await session.flush()

    async def _query(self, session: AsyncSession, user_id: int) -> FlawListItem:
        items, count = await query_flaws(
            session,
            user_id=user_id,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
        )
        assert count == 1
        return items[0]

    @pytest.mark.asyncio
    async def test_item_carries_board_after_move_and_reply(self, db_session: object) -> None:
        session = cast(AsyncSession, db_session)
        await self._seed(session, user_id=88851, move_san="Nf3", reply="b8c6")
        item = await self._query(session, 88851)
        assert item.fen == self._FEN_BEFORE
        assert item.fen_after == self._FEN_AFTER_NF3
        assert item.move_uci == "g1f3"
        # The reply is the ply + 1 row's best move, not the flaw row's (that one is the
        # move that should have been played).
        assert item.reply_move == "b8c6"
        assert item.best_move == "d2d4"

    @pytest.mark.asyncio
    async def test_reply_is_null_without_the_next_row(self, db_session: object) -> None:
        """The flaw is the game's last stored move: board and move still replay."""
        session = cast(AsyncSession, db_session)
        await self._seed(session, user_id=88852, move_san="Nf3", reply=None, with_reply_row=False)
        item = await self._query(session, 88852)
        assert item.reply_move is None
        assert item.fen_after == self._FEN_AFTER_NF3
        assert item.move_uci == "g1f3"

    @pytest.mark.asyncio
    async def test_unreplayable_move_leaves_board_fields_null(self, db_session: object) -> None:
        """No SAN on the flaw's row: the card falls back to the board before the move (D-07)."""
        session = cast(AsyncSession, db_session)
        await self._seed(session, user_id=88853, move_san=None, reply="b8c6")
        item = await self._query(session, 88853)
        assert item.fen_after is None
        assert item.move_uci is None
        assert item.reply_move == "b8c6"

    @pytest.mark.asyncio
    async def test_reply_falls_back_to_the_first_move_of_the_stored_line(
        self, db_session: object
    ) -> None:
        """No best_move on the ply + 1 row but its refutation line is stored: the reply is
        the line's first move, so an allowed tactic keeps its arrow and its depth number."""
        session = cast(AsyncSession, db_session)
        await self._seed(
            session, user_id=88854, move_san="Nf3", reply=None, reply_pv="b8c6 d2d4 c5d4"
        )
        item = await self._query(session, 88854)
        assert item.reply_move == "b8c6"

    @pytest.mark.asyncio
    async def test_stored_best_move_wins_over_the_stored_line(self, db_session: object) -> None:
        """Both stored and different: best_move, the move the analysis board draws."""
        session = cast(AsyncSession, db_session)
        await self._seed(session, user_id=88855, move_san="Nf3", reply="d7d6", reply_pv="b8c6 d2d4")
        item = await self._query(session, 88855)
        assert item.reply_move == "d7d6"

    @pytest.mark.asyncio
    async def test_move_that_contradicts_its_board_is_reported_once(
        self, db_session: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A stored SAN that cannot be played on the stored board reaches Sentry."""
        session = cast(AsyncSession, db_session)
        messages: list[str] = []
        monkeypatch.setattr(
            "app.repositories.library_repository.sentry_sdk.capture_message",
            lambda message, **_kwargs: messages.append(message),
        )
        # No rook can reach d4 after 1. e4 c5.
        await self._seed(session, user_id=88856, move_san="Rd4", reply="b8c6")
        item = await self._query(session, 88856)
        assert item.fen_after is None
        assert messages == ["Flaw move does not replay on its stored board"]

    @pytest.mark.asyncio
    async def test_expected_fallbacks_are_not_reported(
        self, db_session: object, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A replayable move and a row without a SAN are both silent."""
        session = cast(AsyncSession, db_session)
        messages: list[str] = []
        monkeypatch.setattr(
            "app.repositories.library_repository.sentry_sdk.capture_message",
            lambda message, **_kwargs: messages.append(message),
        )
        await self._seed(session, user_id=88857, move_san="Nf3", reply="b8c6")
        await self._query(session, 88857)
        await self._seed(session, user_id=88858, move_san=None, reply="b8c6")
        await self._query(session, 88858)
        assert messages == []


async def _seed_facepalm_band_game(
    session: AsyncSession, *, user_id: int, targets: tuple[float, ...] = _FP_BAND_TARGETS
) -> int:
    """Seed one white-user game with the spread of scored blunders (facts, D-01).

    ply is 0-based with White on even plies: even plies are the user's moves. The odd-ply
    row is a scored OPPONENT blunder that never lists in the Flaws list (D-05).
    """
    game = await _seed_game_with_flaw(session, user_id=user_id)
    ply = 2
    for target in targets:
        await _seed_non_tactic_flaw(
            session, user_id=user_id, game_id=game.id, ply=ply, facepalm_target=target
        )
        ply += 2
    await _seed_non_tactic_flaw(session, user_id=user_id, game_id=game.id, ply=ply)
    await _seed_non_tactic_flaw(
        session,
        user_id=user_id,
        game_id=game.id,
        ply=ply + 2,
        severity=_FP_SEVERITY_MISTAKE,
    )
    await _seed_non_tactic_flaw(
        session,
        user_id=user_id,
        game_id=game.id,
        ply=3,
        facepalm_target=_FP_OPPONENT_SCORE,
    )
    return game.id


class TestFacepalmChipQueryFlaws:
    """query_flaws carries the chip expression for scored rows and None for unscored ones."""

    @pytest.mark.asyncio
    async def test_item_carries_expression_score_or_none(self, db_session: object) -> None:
        """FlawListItem.facepalm_score is the expression value for scored rows, None otherwise."""
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        await ensure_test_user(session, _FP_USER_ID)
        await _seed_facepalm_band_game(session, user_id=_FP_USER_ID)

        items, _ = await query_flaws(
            session,
            user_id=_FP_USER_ID,
            severity=[],
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            limit=100,
        )
        scored = sorted(i.facepalm_score for i in items if i.facepalm_score is not None)
        assert scored == pytest.approx(sorted(_FP_BAND_TARGETS), abs=SEED_FACEPALM_TOLERANCE)
        assert sum(1 for i in items if i.facepalm_score is None) == 2


# ---------------------------------------------------------------------------
# Flaws-filter severity tags (Phase 260 D-08): the truth table on both consumers of the
# shared clause builder, the Flaws list (query_flaws) and the Games EXISTS
# (query_filtered_games).
# ---------------------------------------------------------------------------

_SEV_FLAWS_USER_ID = 26010
_SEV_GAMES_USER_ID = 26011
# The cut is never a literal (D-21): each target sits one margin either side of the stats cut.
_SEV_ABOVE_CUT = FACEPALM_STATS_MIN + SEED_FACEPALM_MARGIN
_SEV_BELOW_CUT = FACEPALM_STATS_MIN - SEED_FACEPALM_MARGIN
_SEV_MISTAKE_INT = 1
_SEV_BLUNDER_INT = 2
# White-user game: even plies are the user's moves, odd plies the opponent's.
_PLY_FACEPALM = 2  # user blunder above the cut
_PLY_OPPONENT_FACEPALM = 3  # opponent blunder above the cut: never matches a filter
_PLY_BLUNDER_BELOW = 4  # user blunder below the cut
_PLY_BLUNDER_UNSCORED = 6  # user blunder with no score: a Blunder, never a Facepalm (D-09)
_PLY_MISTAKE = 8  # user mistake

# (selected tags, plies the Flaws list returns). Every row of the D-08 table, plus the
# empty selection and the remaining subsets. The opponent ply never appears.
_SEVERITY_TAG_CASES: tuple[tuple[tuple[FlawSeverityFilter, ...], set[int]], ...] = (
    (("facepalm",), {_PLY_FACEPALM}),
    (("blunder",), {_PLY_BLUNDER_BELOW, _PLY_BLUNDER_UNSCORED}),
    (("blunder", "facepalm"), {_PLY_FACEPALM, _PLY_BLUNDER_BELOW, _PLY_BLUNDER_UNSCORED}),
    (("mistake", "facepalm"), {_PLY_MISTAKE, _PLY_FACEPALM}),
    (("mistake",), {_PLY_MISTAKE}),
    (("blunder", "mistake"), {_PLY_MISTAKE, _PLY_BLUNDER_BELOW, _PLY_BLUNDER_UNSCORED}),
    (
        FLAW_SEVERITY_FILTER_VALUES,
        {_PLY_FACEPALM, _PLY_BLUNDER_BELOW, _PLY_BLUNDER_UNSCORED, _PLY_MISTAKE},
    ),
    (
        (),
        {_PLY_FACEPALM, _PLY_BLUNDER_BELOW, _PLY_BLUNDER_UNSCORED, _PLY_MISTAKE},
    ),
)


def _severity_case_id(case: tuple[tuple[FlawSeverityFilter, ...], set[int]]) -> str:
    return "+".join(case[0]) or "none"


class TestFlawSeverityTags:
    """The D-08 table on query_flaws and on the Games EXISTS."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("case", _SEVERITY_TAG_CASES, ids=_severity_case_id)
    async def test_query_flaws_severity_tags_follow_d08(
        self,
        db_session: object,
        case: tuple[tuple[FlawSeverityFilter, ...], set[int]],
    ) -> None:
        from tests.conftest import ensure_test_user

        tags, expected_plies = case
        session = cast(AsyncSession, db_session)
        await ensure_test_user(session, _SEV_FLAWS_USER_ID)
        game = await _seed_game_with_flaw(session, user_id=_SEV_FLAWS_USER_ID)
        for ply, severity, target in (
            (_PLY_FACEPALM, _SEV_BLUNDER_INT, _SEV_ABOVE_CUT),
            (_PLY_BLUNDER_BELOW, _SEV_BLUNDER_INT, _SEV_BELOW_CUT),
            (_PLY_BLUNDER_UNSCORED, _SEV_BLUNDER_INT, None),
            (_PLY_MISTAKE, _SEV_MISTAKE_INT, None),
            (_PLY_OPPONENT_FACEPALM, _SEV_BLUNDER_INT, _SEV_ABOVE_CUT),
        ):
            await _seed_non_tactic_flaw(
                session,
                user_id=_SEV_FLAWS_USER_ID,
                game_id=game.id,
                ply=ply,
                severity=severity,
                facepalm_target=target,
            )

        items, count = await query_flaws(
            session,
            user_id=_SEV_FLAWS_USER_ID,
            severity=tags,
            tags=[],
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            color=None,
            limit=100,
        )
        assert {item.ply for item in items} == expected_plies
        assert count == len(expected_plies)

    @pytest.mark.asyncio
    async def test_chip_score_and_severity_clause_agree_on_the_same_rows(
        self, db_session: object
    ) -> None:
        """The returned chip value and the severity clause read one score (D-01).

        Over a grid of seeded scores spanning the whole scale (two straddling the cut), every
        row listed under Facepalm carries a chip at or above FACEPALM_STATS_MIN and every row
        listed under Blunder carries a chip below it or none. If the clause ever built its own
        expression instead of the bound chip, a row could be listed under one tag while its
        chip says the other.
        """
        from tests.conftest import ensure_test_user

        user_id = _SEV_FLAWS_USER_ID + 100
        session = cast(AsyncSession, db_session)
        await ensure_test_user(session, user_id)
        await _seed_facepalm_band_game(session, user_id=user_id)

        async def listed(tags: list[FlawSeverityFilter]) -> list[FlawListItem]:
            items, _ = await query_flaws(
                session,
                user_id=user_id,
                severity=tags,
                tags=[],
                time_control=None,
                platform=None,
                rated=None,
                include_bot_games=True,
                from_date=None,
                to_date=None,
                color=None,
                limit=100,
            )
            return list(items)

        facepalms = await listed(["facepalm"])
        blunders = await listed(["blunder"])
        both = await listed(["blunder", "facepalm"])

        assert facepalms, "the grid seeds scores above the cut"
        assert all(i.facepalm_score is not None for i in facepalms)
        assert all(
            i.facepalm_score is not None and i.facepalm_score >= FACEPALM_STATS_MIN
            for i in facepalms
        )
        assert blunders, "the grid seeds scored rows below the cut and an unscored one"
        assert all(
            i.facepalm_score is None or i.facepalm_score < FACEPALM_STATS_MIN for i in blunders
        )
        # Blunder and Facepalm partition the stored blunders: disjoint, and together all of them.
        facepalm_plies = {i.ply for i in facepalms}
        blunder_plies = {i.ply for i in blunders}
        assert facepalm_plies.isdisjoint(blunder_plies)
        assert facepalm_plies | blunder_plies == {i.ply for i in both}

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        ("tags", "expected_kinds"),
        [
            (("facepalm",), {"facepalm"}),
            (("blunder",), {"below", "unscored"}),
            (("blunder", "facepalm"), {"facepalm", "below", "unscored"}),
            (("mistake", "facepalm"), {"mistake", "facepalm"}),
            (("mistake",), {"mistake"}),
            (("blunder", "mistake"), {"mistake", "below", "unscored"}),
            # All three tags and no tag both mean "no narrowing" (D-08, review WR-01): the
            # EXISTS is not applied, so the plain archive lists every game, including the one
            # whose only flaw is the opponent's.
            (FLAW_SEVERITY_FILTER_VALUES, {"facepalm", "below", "unscored", "mistake", "opponent"}),
            ((), {"facepalm", "below", "unscored", "mistake", "opponent"}),
        ],
        ids=lambda v: "+".join(v) if isinstance(v, tuple) and v else "none",
    )
    async def test_games_severity_tags_follow_d08(
        self,
        db_session: object,
        tags: tuple[FlawSeverityFilter, ...],
        expected_kinds: set[str],
    ) -> None:
        from tests.conftest import ensure_test_user

        session = cast(AsyncSession, db_session)
        await ensure_test_user(session, _SEV_GAMES_USER_ID)
        # One game per row kind; the "opponent" game holds only the opponent's above-cut blunder.
        seeds: dict[str, tuple[int, int, float | None]] = {
            "facepalm": (_PLY_FACEPALM, _SEV_BLUNDER_INT, _SEV_ABOVE_CUT),
            "below": (_PLY_FACEPALM, _SEV_BLUNDER_INT, _SEV_BELOW_CUT),
            "unscored": (_PLY_FACEPALM, _SEV_BLUNDER_INT, None),
            "mistake": (_PLY_FACEPALM, _SEV_MISTAKE_INT, None),
            "opponent": (_PLY_OPPONENT_FACEPALM, _SEV_BLUNDER_INT, _SEV_ABOVE_CUT),
        }
        game_kind: dict[int, str] = {}
        for kind, (ply, severity, target) in seeds.items():
            game = await _seed_game_with_flaw(session, user_id=_SEV_GAMES_USER_ID)
            await _seed_non_tactic_flaw(
                session,
                user_id=_SEV_GAMES_USER_ID,
                game_id=game.id,
                ply=ply,
                severity=severity,
                facepalm_target=target,
            )
            game_kind[game.id] = kind

        games, matched = await query_filtered_games(
            session,
            _SEV_GAMES_USER_ID,
            time_control=None,
            platform=None,
            rated=None,
            include_bot_games=True,
            from_date=None,
            to_date=None,
            flaw_severity=tags,
            offset=0,
            limit=100,
        )
        assert {game_kind[g.id] for g in games} == expected_kinds
        assert matched == len(expected_kinds)

    @pytest.mark.asyncio
    async def test_games_all_three_tags_equal_no_tag(self, db_session: object) -> None:
        """All three tags is "no narrowing" exactly like no tag on the Games path (D-08, WR-01).

        The archive here holds a flawless game and a game whose only flaw is the opponent's;
        both must list under all three tags, not only under no tag. Bug fixed: a full
        selection used to add the user-flaw EXISTS and silently hide both.
        """
        from tests.conftest import ensure_test_user

        user_id = _SEV_GAMES_USER_ID + 100
        session = cast(AsyncSession, db_session)
        await ensure_test_user(session, user_id)
        flawless = await _seed_game_with_flaw(session, user_id=user_id)
        opponent_only = await _seed_game_with_flaw(session, user_id=user_id)
        await _seed_non_tactic_flaw(
            session,
            user_id=user_id,
            game_id=opponent_only.id,
            ply=_PLY_OPPONENT_FACEPALM,
            severity=_SEV_BLUNDER_INT,
            facepalm_target=_SEV_ABOVE_CUT,
        )
        own = await _seed_game_with_flaw(session, user_id=user_id)
        await _seed_non_tactic_flaw(
            session,
            user_id=user_id,
            game_id=own.id,
            ply=_PLY_MISTAKE,
            severity=_SEV_MISTAKE_INT,
            facepalm_target=None,
        )

        async def listed(tags: tuple[FlawSeverityFilter, ...]) -> tuple[set[int], int]:
            games, matched = await query_filtered_games(
                session,
                user_id,
                time_control=None,
                platform=None,
                rated=None,
                include_bot_games=True,
                from_date=None,
                to_date=None,
                flaw_severity=tags,
                offset=0,
                limit=100,
            )
            return {g.id for g in games}, matched

        all_three_ids, all_three_matched = await listed(FLAW_SEVERITY_FILTER_VALUES)
        no_tag_ids, no_tag_matched = await listed(())
        assert all_three_ids == no_tag_ids == {flawless.id, opponent_only.id, own.id}
        assert all_three_matched == no_tag_matched == 3
