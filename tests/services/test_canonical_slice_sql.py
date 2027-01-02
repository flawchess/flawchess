"""Tests for ``app.services.canonical_slice_sql`` — pooled shape.

These tests assert the pooled-per-user contract.
They replace the earlier per-cell tests that asserted ``apply_floor``,
``elo_bucket`` projections, and ``g.time_control_bucket::text = su.tc_bucket``
predicates.

Preserved verbatim from the per-cell tests:

* ``test_sparse_exclusion_sql_parametrises_columns`` — the helper is the
  only remaining consumer post-refactor.

Substring matching is the assertion style throughout. Byte-identical SQL
matching is enforced separately by
``tests/scripts/test_gen_global_percentile_cdf_unchanged.py``.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

import pytest
from sqlalchemy import text

from app.services.canonical_slice_sql import (
    CLOCK_GAP_MIN_POOL_N,
    MEDIAN_ANCHOR_MIN_GAMES,
    NET_FLAG_RATE_MIN_POOL_N,
    RECENCY_WINDOW_MONTHS,
    RECENT_GAMES_PER_TC_CAP,
    TIME_PRESSURE_CLOCK_PCT_THRESHOLD,
    TIME_PRESSURE_MIN_PRESSURED_N,
    TimeControlBucket,
    _chesscom_conversion_values_sql,
    _recent_capped_per_tc_cte,
    elo_bucket_expr,
    equal_footing_filter_sql,
    per_user_cte_median_anchor,
    per_user_cte_score_gap_tc,
    ranked_games_sql,
    selected_users_cte,
    sparse_exclusion_sql,
)
from app.services.chesscom_to_lichess import composed_chesscom_to_lichess_grid

# ---------------------------------------------------------------------------
# Baseline SQL for the non-blend regression guard.
#
# Captured from ``per_user_cte_median_anchor('rapid', source='benchmark')``
# at the git state before blend mode was added (a9d5431a). This constant is the regression
# pin for the cohort-CDF benchmark-side call path. Test A1 asserts
# byte-for-byte equality against this string — any drift in the non-blend
# code path (whitespace, column reorder, helper extraction, comment change)
# trips the test deterministically.
# ---------------------------------------------------------------------------

_BASELINE_PER_USER_CTE_MEDIAN_ANCHOR_RAPID_BENCHMARK: str = (
    "recent_capped AS (\n"
    "  SELECT g.id, g.user_id, g.user_color, g.result, g.played_at\n"
    "  FROM (\n"
    "    SELECT g.*,\n"
    "           row_number() OVER (PARTITION BY g.user_id\n"
    "                              ORDER BY g.played_at DESC) AS rn\n"
    "    FROM games g\n"
    "    JOIN selected_users su ON su.user_id = g.user_id\n"
    "    WHERE g.rated AND NOT g.is_computer_game AND g.initial_fen IS NULL\n"
    "      AND g.white_rating IS NOT NULL AND g.black_rating IS NOT NULL\n"
    "      AND g.played_at >= NOW() - INTERVAL '36 months'\n"
    "      AND abs((CASE WHEN g.user_color='white' THEN g.white_rating ELSE g.black_rating END) - (CASE WHEN g.user_color='white' THEN g.black_rating ELSE g.white_rating END)) <= 100\n"
    "      AND g.time_control_bucket = 'rapid'\n"
    "  ) g\n"
    "  WHERE g.rn <= 1000\n"
    "),\n"
    "recent_capped_no_daily AS (\n"
    "  SELECT rc.*\n"
    "  FROM recent_capped rc\n"
    "  JOIN games g ON g.id = rc.id\n"
    "  WHERE NOT (g.platform = 'chess.com' AND g.time_control_str LIKE '1/%')\n"
    "    \n"
    "),\n"
    "per_user_anchor AS (\n"
    "  SELECT\n"
    "    rc.user_id,\n"
    "    percentile_cont(0.5) WITHIN GROUP (ORDER BY (CASE WHEN g.user_color::text='white' THEN g.white_rating ELSE g.black_rating END))::int AS anchor_rating,\n"
    "    count(*) AS n_games\n"
    "  FROM recent_capped_no_daily rc\n"
    "  JOIN games g ON g.id = rc.id\n"
    "  GROUP BY rc.user_id\n"
    "  HAVING count(*) >= 30\n"
    ")"
)


# ---------------------------------------------------------------------------
# Parametrise constants.
# ---------------------------------------------------------------------------

_SOURCES: tuple[Literal["benchmark", "single_user"], ...] = ("benchmark", "single_user")


# ---------------------------------------------------------------------------
# Negative regression guards — repointed to per_user_cte_score_gap_tc.
# ---------------------------------------------------------------------------


class TestPooledShapeNegativeGuards:
    """Negative-property regression guards for the live per-TC builders.

    The non-per-TC builders no longer exist. These
    guards are repointed to ``per_user_cte_score_gap_tc`` as a
    representative live builder — it uses the same SQL-generation path, so a
    regression that injects elo_bucket/tc_bucket/sparse-cell into the per-TC
    family would be caught here.
    """

    @pytest.mark.parametrize("source", _SOURCES)
    def test_no_elo_bucket_in_live_tc_builder(
        self, source: Literal["benchmark", "single_user"]
    ) -> None:
        """``elo_bucket`` must not appear in the live per-TC builder output."""
        sql = per_user_cte_score_gap_tc("bullet", source=source)
        assert "elo_bucket" not in sql, (
            f"elo_bucket leaked into per_user_cte_score_gap_tc/bullet/{source} (D-5)"
        )

    @pytest.mark.parametrize("source", _SOURCES)
    def test_no_tc_bucket_leak_in_live_tc_builder(
        self, source: Literal["benchmark", "single_user"]
    ) -> None:
        """``tc_bucket`` must not appear outside the time_control_bucket filter in the live builder."""
        sql = per_user_cte_score_gap_tc("bullet", source=source)
        # The per-TC predicate uses time_control_bucket (OK); tc_bucket is the per-cell artifact.
        non_window_tc = sql.replace("time_control_bucket", "")
        assert "tc_bucket" not in non_window_tc, (
            f"tc_bucket leaked into per_user_cte_score_gap_tc/bullet/{source} (D-5)"
        )

    @pytest.mark.parametrize("source", _SOURCES)
    def test_no_per_tc_join_predicate_from_old_schema(
        self, source: Literal["benchmark", "single_user"]
    ) -> None:
        """``g.time_control_bucket::text = su.tc_bucket`` must be absent.

        Regression guard: this join predicate was the per-cell schema artifact.
        The live per-TC builders use ``AND g.time_control_bucket = '{tc}'``
        directly in the WHERE clause; the old join form must stay gone.
        """
        sql = per_user_cte_score_gap_tc("bullet", source=source)
        assert "g.time_control_bucket::text = su.tc_bucket" not in sql, (
            f"old per-TC join predicate must NOT appear in per_user_cte_score_gap_tc/bullet/{source}"
        )

    @pytest.mark.parametrize("source", _SOURCES)
    def test_no_sparse_cell_literal_in_live_tc_builder(
        self, source: Literal["benchmark", "single_user"]
    ) -> None:
        """Per-row sparse-cell exclusion is gone from the live per-TC builder.

        Sparse-cell exclusion lives in ``selected_users_cte("benchmark")`` only.
        """
        sql = per_user_cte_score_gap_tc("bullet", source=source)
        assert "tc_bucket = 'classical'" not in sql, (
            f"sparse_exclusion_sql leaked into per_user_cte_score_gap_tc/bullet/{source}"
        )


# ---------------------------------------------------------------------------
# Per-TC cap appears exactly once — repointed guard (was TestRecencyWindow).
# ---------------------------------------------------------------------------


def test_cap_appears_once_per_builder_output() -> None:
    """``<= {cap}`` should appear exactly once in the rendered SQL (single capping site).

    Repointed to ``per_user_cte_score_gap_tc`` after removal of the dead
    non-per-TC builders. The per-TC builder uses _recent_capped_per_tc_cte
    which caps exactly once; this guard catches any accidental double-cap.
    """
    sql = per_user_cte_score_gap_tc("bullet", source="single_user")
    cap_count = sql.count(f"<= {RECENT_GAMES_PER_TC_CAP}")
    assert cap_count == 1, (
        f"expected exactly one ``<= {RECENT_GAMES_PER_TC_CAP}`` occurrence in score_gap_tc/bullet, "
        f"got {cap_count}"
    )


# ---------------------------------------------------------------------------
# Test class: cohort dedup (selected_users_cte).
# ---------------------------------------------------------------------------


class TestCohortDedup:
    """Selected-users CTE — benchmark dedup, single_user CAST preserved."""

    def test_benchmark_cohort_groups_by_lower_username(self) -> None:
        sql = selected_users_cte(source="benchmark")
        assert "GROUP BY lower(bsu.lichess_username)" in sql, (
            "benchmark cohort must dedup by lower(lichess_username) (D-1)"
        )

    def test_benchmark_cohort_drops_sparse_only_members(self) -> None:
        sql = selected_users_cte(source="benchmark")
        assert "bool_or(NOT (bsu.rating_bucket = 2400 AND bsu.tc_bucket = 'classical'))" in sql, (
            "benchmark cohort must drop (2400, classical)-only members via bool_or (D-1)"
        )

    def test_benchmark_cohort_emits_user_id(self) -> None:
        """The pooled per-user CTE only needs ``user_id`` from the cohort CTE."""
        sql = selected_users_cte(source="benchmark")
        assert "AS user_id" in sql, "benchmark cohort must project user_id"
        # tc_bucket / selection_rating_bucket / median_elo are no longer needed.
        # No hard absence assertion — the next test class covers this.

    def test_single_user_cte_uses_cast_form(self) -> None:
        """Security: ``CAST(:user_id AS int)`` is load-bearing."""
        sql = selected_users_cte(source="single_user")
        assert "CAST(:user_id AS int) AS user_id" in sql

    def test_single_user_cte_bindparam_detected_by_sqlalchemy(self) -> None:
        """``text(sql).compile().params`` must list ``user_id`` (regression #1)."""
        sql = selected_users_cte(source="single_user")
        params = list(text(sql).compile().params)
        assert params == ["user_id"], (
            f"expected exactly one bindparam 'user_id', got {params!r} "
            f"(SQLAlchemy did not detect :user_id — the `::int` shorthand "
            f"cast confuses the tokeniser; use CAST(:user_id AS int))"
        )

    def test_single_user_cte_round_trip_does_not_raise(self) -> None:
        """``text(sql).bindparams(user_id=42)`` must NOT raise ArgumentError."""
        sql = selected_users_cte(source="single_user")
        wrapped = f"WITH {sql} SELECT user_id FROM selected_users"
        bound = text(wrapped).bindparams(user_id=42)
        assert bound is not None

    def test_single_user_cte_no_benchmark_tables(self) -> None:
        """No benchmark-table joins on the single_user path."""
        sql = selected_users_cte(source="single_user")
        assert "benchmark_selected_users" not in sql
        assert "benchmark_ingest_checkpoints" not in sql


# ---------------------------------------------------------------------------
# Test class: exported helpers.
# ---------------------------------------------------------------------------


class TestExportedHelpers:
    """``equal_footing_filter_sql`` / ``elo_bucket_expr`` / ``sparse_exclusion_sql`` still export."""

    def test_equal_footing_filter_sql_is_constant(self) -> None:
        first = equal_footing_filter_sql()
        second = equal_footing_filter_sql()
        assert first == second
        assert "<= 100" in first
        assert "white_rating" in first or "g.user_color" in first

    def test_elo_bucket_expr_format(self) -> None:
        expr = elo_bucket_expr("user_elo_at_game")
        lowered = expr.lower()
        assert "case when" in lowered
        assert "user_elo_at_game" in expr
        for anchor in ("800", "1200", "1600", "2000", "2400"):
            assert anchor in expr
        assert "null" in lowered

        # Alias substitutes cleanly.
        expr_alt = elo_bucket_expr("g_elo")
        assert "g_elo" in expr_alt
        assert "user_elo_at_game" not in expr_alt

    def test_sparse_exclusion_sql_parametrises_columns(self) -> None:
        """Column-substitution + injection-vector guard.

        The function itself is no longer invoked by ``per_user_cte_*``
        (sparse exclusion lives at cohort selection now). It IS still
        used by ``scripts/gen_global_percentile_cdf.py:_build_per_bucket_sanity_query``,
        and the test verifies the substitution contract for that consumer.
        """
        standard = sparse_exclusion_sql("elo_bucket", "tc_bucket")
        assert "elo_bucket" in standard
        assert "tc_bucket" in standard
        assert "2400" in standard
        assert "classical" in standard

        alt = sparse_exclusion_sql("elo_col_alias", "tc_col_alias")
        assert "elo_col_alias" in alt
        assert "tc_col_alias" in alt
        assert "2400" in alt

        assert standard != alt

        for result in (standard, alt):
            lowered = result.lower()
            assert ";" not in result
            assert "union" not in lowered
            assert "drop" not in lowered


# ---------------------------------------------------------------------------
# per-TC pooled-aggregate builders.
# ---------------------------------------------------------------------------

_TIME_PRESSURE_TCS: tuple[TimeControlBucket, ...] = (
    "bullet",
    "blitz",
    "rapid",
    "classical",
)
_PER_TC_METRIC_FAMILIES: tuple[str, ...] = (
    "time_pressure_score_gap",
    "clock_gap",
    "net_flag_rate",
)


class TestPerTcConstants:
    """Module-level constants for per-TC builders."""

    def test_time_pressure_clock_pct_threshold_is_locked_to_040(self) -> None:
        assert TIME_PRESSURE_CLOCK_PCT_THRESHOLD == 0.40

    def test_time_pressure_min_pressured_n_is_30(self) -> None:
        assert TIME_PRESSURE_MIN_PRESSURED_N == 30

    def test_clock_gap_min_pool_n_is_30(self) -> None:
        assert CLOCK_GAP_MIN_POOL_N == 30

    def test_net_flag_rate_min_pool_n_is_30(self) -> None:
        assert NET_FLAG_RATE_MIN_POOL_N == 30


class TestRecentCappedPerTcCte:
    """The per-TC ``recent_capped`` CTE."""

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_emits_per_tc_predicate(self, tc: TimeControlBucket) -> None:
        sql = _recent_capped_per_tc_cte(snapshot_date=None, tc=tc)
        assert f"g.time_control_bucket = '{tc}'" in sql, f"per-TC predicate missing for tc={tc!r}"

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_partition_collapses_to_per_user(self, tc: TimeControlBucket) -> None:
        """When restricted to one TC, ROW_NUMBER PARTITION simplifies to (user_id)."""
        sql = _recent_capped_per_tc_cte(snapshot_date=None, tc=tc)
        normalised = " ".join(sql.split())
        assert (
            "row_number() OVER (PARTITION BY g.user_id ORDER BY g.played_at DESC)" in normalised
        ), f"partition should collapse to per-user for tc={tc!r}"
        # The full per-(user, tc) partition from the pooled-TC form must NOT appear here.
        assert "PARTITION BY g.user_id, g.time_control_bucket" not in normalised, (
            f"per-(user, TC) partition leaked into per-TC variant for tc={tc!r}"
        )

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_cap_present(self, tc: TimeControlBucket) -> None:
        sql = _recent_capped_per_tc_cte(snapshot_date=None, tc=tc)
        assert f"WHERE g.rn <= {RECENT_GAMES_PER_TC_CAP}" in sql

    def test_classical_tc_string_substitution(self) -> None:
        sql = _recent_capped_per_tc_cte(snapshot_date=None, tc="classical")
        assert "g.time_control_bucket = 'classical'" in sql
        assert "g.time_control_bucket = 'bullet'" not in sql

    def test_snapshot_date_default_renders_now(self) -> None:
        sql = _recent_capped_per_tc_cte(snapshot_date=None, tc="bullet")
        assert f"NOW() - INTERVAL '{RECENCY_WINDOW_MONTHS} months'" in sql

    def test_snapshot_date_explicit_renders_iso_date(self) -> None:
        sql = _recent_capped_per_tc_cte(snapshot_date=date(2026, 3, 31), tc="bullet")
        assert f"DATE '2026-03-31' - INTERVAL '{RECENCY_WINDOW_MONTHS} months'" in sql
        assert "NOW() - INTERVAL" not in sql


# ---------------------------------------------------------------------------
# per-TC builders + dispatcher widening.
# ---------------------------------------------------------------------------


class TestPerTcBuilders:
    """The three new per-TC builder families."""

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_time_pressure_score_gap_emits_per_tc_predicate_and_dual_having(
        self, tc: TimeControlBucket, source: Literal["benchmark", "single_user"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_time_pressure_score_gap

        sql = per_user_cte_time_pressure_score_gap(tc, source=source)
        normalised = " ".join(sql.split())
        assert f"g.time_control_bucket = '{tc}'" in sql
        assert "HAVING count(*) FILTER (WHERE user_clock_pct < 0.40) >= 30" in normalised, (
            "user-pressured ≥30 HAVING gate missing"
        )
        assert "count(*) FILTER (WHERE opp_clock_pct < 0.40) >= 30" in normalised, (
            "opp-pressured ≥30 HAVING gate missing"
        )
        # per_user_values shape
        pv_idx = sql.find("per_user_values")
        assert pv_idx != -1
        block = sql[pv_idx:]
        assert "metric_value" in block
        assert "n_games" in block

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_clock_gap_emits_per_tc_predicate_and_pool_having(
        self, tc: TimeControlBucket, source: Literal["benchmark", "single_user"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_clock_gap

        sql = per_user_cte_clock_gap(tc, source=source)
        assert f"g.time_control_bucket = '{tc}'" in sql
        assert "HAVING count(*) >= 30" in sql
        pv_idx = sql.find("per_user_values")
        assert pv_idx != -1
        block = sql[pv_idx:]
        assert "metric_value" in block
        assert "n_games" in block

    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_net_flag_rate_emits_per_tc_predicate_and_pool_having(
        self, tc: TimeControlBucket, source: Literal["benchmark", "single_user"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_net_flag_rate

        sql = per_user_cte_net_flag_rate(tc, source=source, snapshot_date=date(2026, 3, 31))
        assert f"g.time_control_bucket = '{tc}'" in sql
        assert "DATE '2026-03-31'" in sql, "snapshot_date should be threaded through"
        assert "HAVING count(*) >= 30" in sql
        pv_idx = sql.find("per_user_values")
        assert pv_idx != -1
        block = sql[pv_idx:]
        assert "metric_value" in block
        assert "n_games" in block


# ---------------------------------------------------------------------------
# per_user_cte_median_anchor SQL builder.
# ---------------------------------------------------------------------------


_MEDIAN_ANCHOR_TCS: tuple[TimeControlBucket, ...] = ("bullet", "blitz", "rapid", "classical")


class TestPerUserCteMedianAnchor:
    """Per-(user, TC) median rating anchor."""

    def test_median_anchor_min_games_constant_is_30(self) -> None:
        """MEDIAN_ANCHOR_MIN_GAMES constant locked to 30."""
        assert MEDIAN_ANCHOR_MIN_GAMES == 30

    @pytest.mark.parametrize("tc", _MEDIAN_ANCHOR_TCS)
    def test_median_anchor_emits_per_user_anchor_cte(self, tc: TimeControlBucket) -> None:
        """Output includes a per_user_anchor CTE for every TC."""
        sql = per_user_cte_median_anchor(tc, source="benchmark")
        assert "per_user_anchor AS" in sql, f"per_user_anchor CTE missing for tc={tc!r}"

    @pytest.mark.parametrize("tc", _MEDIAN_ANCHOR_TCS)
    def test_median_anchor_uses_percentile_cont(self, tc: TimeControlBucket) -> None:
        """SQL uses percentile_cont(0.5) WITHIN GROUP."""
        sql = per_user_cte_median_anchor(tc, source="benchmark")
        assert "percentile_cont(0.5)" in sql, f"median aggregate missing for tc={tc!r}"
        assert "WITHIN GROUP" in sql, f"WITHIN GROUP clause missing for tc={tc!r}"

    @pytest.mark.parametrize("tc", _MEDIAN_ANCHOR_TCS)
    def test_daily_classical_drop_present_for_all_tcs(self, tc: TimeControlBucket) -> None:
        """Daily-classical drop is unconditional on tc.

        The drop runs symmetrically for ALL 4 TCs: chess.com Daily games are
        bucketed `classical` by the import pipeline but the median anchor
        excludes them everywhere for structural symmetry.
        """
        sql = per_user_cte_median_anchor(tc, source="benchmark")
        assert "g.platform = 'chess.com'" in sql, (
            f"Daily drop chess.com clause missing for tc={tc!r}"
        )
        assert "time_control_str LIKE '1/%'" in sql, (
            f"Daily LIKE '1/%' clause missing for tc={tc!r}"
        )

    def test_platform_filter_lichess_emits_clause(self) -> None:
        """platform='lichess' adds AND g.platform = 'lichess' to the WHERE."""
        sql = per_user_cte_median_anchor("rapid", source="benchmark", platform="lichess")
        assert "g.platform = 'lichess'" in sql

    def test_platform_filter_chesscom_emits_clause(self) -> None:
        """platform='chesscom' translates to AND g.platform = 'chess.com'.

        The AnchorSource Literal value ``'chesscom'`` is mapped to the games
        table's storage literal ``'chess.com'`` (with the dot, per
        ``app/services/normalization.py``) at SQL-emit time. The builder
        accepts the dotless caller-side literal; the emitted SQL uses the
        dotted storage literal.
        """
        sql = per_user_cte_median_anchor("rapid", source="benchmark", platform="chesscom")
        assert "g.platform = 'chess.com'" in sql, (
            "platform='chesscom' must translate to the storage literal 'chess.com'"
        )

    def test_platform_none_omits_filter(self) -> None:
        """platform=None produces no platform filter beyond the Daily drop."""
        sql = per_user_cte_median_anchor("rapid", source="benchmark", platform=None)
        # The Daily-drop clause references chess.com — that's expected. We need
        # to confirm there's no STANDALONE `AND g.platform = '<value>'` filter.
        # (We can't grep "g.platform = 'chess.com'" because the Daily drop uses
        # exactly that literal; instead assert the standalone-filter is
        # absent by looking for the exact emitted form.)
        assert "AND g.platform = 'lichess'" not in sql

    def test_default_min_games_uses_constant(self) -> None:
        """Default min_games is sourced from MEDIAN_ANCHOR_MIN_GAMES."""
        sql = per_user_cte_median_anchor("rapid", source="benchmark")
        assert f"HAVING count(*) >= {MEDIAN_ANCHOR_MIN_GAMES}" in sql
        assert "HAVING count(*) >= 30" in sql  # belt-and-braces: also locked to 30

    def test_min_games_override_substitutes_in_having(self) -> None:
        """Explicit min_games override is f-stringed into the HAVING clause."""
        sql = per_user_cte_median_anchor("rapid", source="benchmark", min_games=50)
        assert "HAVING count(*) >= 50" in sql
        assert "HAVING count(*) >= 30" not in sql, "Override must replace the default 30"

    @pytest.mark.parametrize("tc", _MEDIAN_ANCHOR_TCS)
    def test_emits_required_projection_columns(self, tc: TimeControlBucket) -> None:
        """per_user_anchor projects user_id, anchor_rating, n_games for the JOIN."""
        sql = per_user_cte_median_anchor(tc, source="benchmark")
        # Locate the per_user_anchor block.
        anchor_idx = sql.find("per_user_anchor AS")
        assert anchor_idx != -1
        block = sql[anchor_idx:]
        assert "user_id" in block, f"user_id projection missing for tc={tc!r}"
        assert "anchor_rating" in block, f"anchor_rating projection missing for tc={tc!r}"
        assert "n_games" in block, f"n_games projection missing for tc={tc!r}"

    def test_source_param_does_not_change_pooled_body(self) -> None:
        """source='benchmark' vs source='single_user' emits identical pooled body."""
        sql_bench = per_user_cte_median_anchor("rapid", source="benchmark")
        sql_single = per_user_cte_median_anchor("rapid", source="single_user")
        assert sql_bench == sql_single, (
            "source parameter must not alter the pooled body — cohort difference "
            "is exclusively in selected_users_cte (D-10)"
        )


# ---------------------------------------------------------------------------
# user_id widening on the existing per-TC
# builders. The cohort-CDF JOIN requires user_id on the
# per_user_values projection of every per-TC builder so the (user_id) JOIN
# with per_user_anchor stays well-defined.
# ---------------------------------------------------------------------------


_PITFALL_1_EXISTING_94_3_BUILDERS: tuple[str, ...] = (
    "time_pressure_score_gap",
    "clock_gap",
    "net_flag_rate",
)


def _per_user_values_block(sql: str) -> str:
    """Return the substring starting at the ``per_user_values AS`` CTE.

    Used by the user_id-widening assertions to scope the ``SELECT user_id,`` probe
    to the metric-emitting CTE rather than upstream CTEs (which may project
    ``user_id`` for unrelated reasons such as the per_user GROUP BY).
    """
    idx = sql.find("per_user_values AS")
    assert idx != -1, "per_user_values AS marker missing"
    return sql[idx:]


class TestUserIdWideningExistingBuilders:
    """Widen the 3 existing per-TC builders.

    The cohort-CDF JOIN joins
    ``per_user_values`` against ``per_user_anchor`` on ``user_id``. Without
    ``user_id`` exposed in ``per_user_values``, the JOIN loses user identity
    and the K=200 ranking by anchor distance is undefined.

    The widening is mechanical: prepend ``user_id,`` to the SELECT projection
    of ``per_user_values`` inside the 3 existing per-TC builders
    (``per_user_cte_time_pressure_score_gap``, ``per_user_cte_clock_gap``,
    ``per_user_cte_net_flag_rate``). The upstream ``per_user`` CTE already
    GROUP BYs user_id (it's a per-user aggregate by construction) so no
    upstream change is needed.
    """

    @pytest.mark.parametrize("builder_family", _PITFALL_1_EXISTING_94_3_BUILDERS)
    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_per_user_values_projects_user_id_for_existing_per_tc_builders(
        self, builder_family: str, tc: TimeControlBucket
    ) -> None:
        """``per_user_values`` projects ``user_id`` on every (existing-family × TC) cell.

        Parametrised: 3 existing builders × 4 TCs = 12 cases.
        """
        from app.services.canonical_slice_sql import (
            per_user_cte_clock_gap,
            per_user_cte_net_flag_rate,
            per_user_cte_time_pressure_score_gap,
        )

        builders = {
            "time_pressure_score_gap": lambda t: per_user_cte_time_pressure_score_gap(
                t, source="single_user"
            ),
            "clock_gap": lambda t: per_user_cte_clock_gap(t, source="single_user"),
            "net_flag_rate": lambda t: per_user_cte_net_flag_rate(t, source="single_user"),
        }
        sql = builders[builder_family](tc)
        block = _per_user_values_block(sql)
        # Tolerant probe: accepts ``SELECT user_id,`` or ``SELECT\n  user_id,``
        # (multi-line emission). Use re.search with whitespace tolerance.
        assert re.search(r"SELECT\s+user_id\s*,", block), (
            f"per_user_values must project user_id for {builder_family}/{tc} "
            f"(Pitfall 1 — cohort-CDF JOIN requirement). Block was:\n{block[:400]}"
        )

    @pytest.mark.parametrize("builder_family", _PITFALL_1_EXISTING_94_3_BUILDERS)
    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_per_user_values_has_user_id_widening_comment_for_existing_builders(
        self, builder_family: str, tc: TimeControlBucket
    ) -> None:
        """Each widened ``per_user_values`` body carries a user_id-widening provenance comment.

        The comment is grep-able so future readers can trace the user_id
        projection to its source decision.
        """
        from app.services.canonical_slice_sql import (
            per_user_cte_clock_gap,
            per_user_cte_net_flag_rate,
            per_user_cte_time_pressure_score_gap,
        )

        builders = {
            "time_pressure_score_gap": lambda t: per_user_cte_time_pressure_score_gap(
                t, source="single_user"
            ),
            "clock_gap": lambda t: per_user_cte_clock_gap(t, source="single_user"),
            "net_flag_rate": lambda t: per_user_cte_net_flag_rate(t, source="single_user"),
        }
        sql = builders[builder_family](tc)
        block = _per_user_values_block(sql)
        assert "user_id widened per Phase 94.4 Pitfall 1" in block, (
            f"Pitfall 1 provenance comment missing in per_user_values for {builder_family}/{tc}; "
            f"block:\n{block[:400]}"
        )

    @pytest.mark.parametrize("builder_family", _PITFALL_1_EXISTING_94_3_BUILDERS)
    @pytest.mark.parametrize("tc", _TIME_PRESSURE_TCS)
    def test_widened_sql_parses_via_sqlalchemy_text(
        self, builder_family: str, tc: TimeControlBucket
    ) -> None:
        """SQLAlchemy ``text()`` accepts the widened SQL shape (parse-level smoke).

        Wraps the builder output in a minimal ``SELECT user_id FROM per_user_values``
        and asserts ``text(sql).compile()`` does not raise. This is a parser
        smoke test, not a DB-execution test — it catches malformed SQL emitted
        by the widening edit (e.g. trailing comma, dangling SELECT).
        """
        from app.services.canonical_slice_sql import (
            per_user_cte_clock_gap,
            per_user_cte_net_flag_rate,
            per_user_cte_time_pressure_score_gap,
        )

        builders = {
            "time_pressure_score_gap": lambda t: per_user_cte_time_pressure_score_gap(
                t, source="single_user"
            ),
            "clock_gap": lambda t: per_user_cte_clock_gap(t, source="single_user"),
            "net_flag_rate": lambda t: per_user_cte_net_flag_rate(t, source="single_user"),
        }
        sql = builders[builder_family](tc)
        # Prepend the single_user `selected_users` preamble so the WITH chain is complete.
        preamble = selected_users_cte(source="single_user")
        wrapped = f"WITH {preamble},\n{sql}\nSELECT user_id FROM per_user_values"
        compiled = text(wrapped).bindparams(user_id=42).compile()
        assert compiled is not None


# ---------------------------------------------------------------------------
# 4 new per-TC ΔES builders + score-gap-bucket bucket_label
# extension to include 'recovery'.
# ---------------------------------------------------------------------------


_NEW_PER_TC_TCS: tuple[TimeControlBucket, ...] = ("bullet", "blitz", "rapid", "classical")
_SCORE_GAP_BUCKETS: tuple[Literal["conversion", "parity", "recovery"], ...] = (
    "conversion",
    "parity",
    "recovery",
)


class TestPerUserCteScoreGapTc:
    """``per_user_cte_score_gap_tc(tc, *, source, snapshot_date)``."""

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_emits_per_tc_predicate(
        self, tc: TimeControlBucket, source: Literal["benchmark", "single_user"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source=source)
        assert f"g.time_control_bucket = '{tc}'" in sql, (
            f"per-TC predicate missing for tc={tc!r}/source={source!r}"
        )

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_per_user_values_projects_user_id_metric_value_n_games(
        self, tc: TimeControlBucket
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block), (
            f"per_user_values must project user_id for score_gap_tc({tc}) (Pitfall 1)"
        )
        assert "metric_value" in block
        assert "n_games" in block

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_metric_value_formula_matches_non_per_tc_analog(self, tc: TimeControlBucket) -> None:
        """metric_value formula: eg_score - non_eg_score (mirrors the pooled-TC form)."""
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source="benchmark")
        assert "(eg_score - non_eg_score) AS metric_value" in sql, (
            f"score_gap metric_value formula divergent for tc={tc!r}"
        )

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_having_floors_match_non_per_tc_analog(self, tc: TimeControlBucket) -> None:
        """HAVING gates both ≥30 (endgame + non-endgame)."""
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source="benchmark")
        assert "HAVING count(*) FILTER (WHERE has_endgame)     >= 30" in sql
        assert "AND count(*) FILTER (WHERE NOT has_endgame) >= 30" in sql

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_user_id_widening_comment_present(self, tc: TimeControlBucket) -> None:
        """Per-TC builders also carry the user_id-widening comment."""
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert "user_id widened per Phase 94.4 Pitfall 1" in block

    def test_source_mode_pooled_body_byte_identical(self) -> None:
        """source='benchmark' vs source='single_user' emit identical pooled body."""
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        bm = per_user_cte_score_gap_tc("blitz", source="benchmark")
        su = per_user_cte_score_gap_tc("blitz", source="single_user")
        assert bm == su, (
            "source parameter must not alter the pooled body for score_gap_tc "
            "(D-10 byte-identical guarantee)"
        )


class TestPerUserCteAchievableTc:
    """``per_user_cte_achievable_tc(tc, *, source, snapshot_date)``."""

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_emits_per_tc_predicate(
        self, tc: TimeControlBucket, source: Literal["benchmark", "single_user"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        sql = per_user_cte_achievable_tc(tc, source=source)
        assert f"g.time_control_bucket = '{tc}'" in sql

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_per_user_values_projects_user_id_metric_value_n_games(
        self, tc: TimeControlBucket
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        sql = per_user_cte_achievable_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block), (
            f"per_user_values must project user_id for achievable_tc({tc}) (Pitfall 1)"
        )
        assert "metric_value" in block
        assert "n_games" in block

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_having_floor_matches_non_per_tc_analog(self, tc: TimeControlBucket) -> None:
        """HAVING gate ≥30 on count(d_i IS NOT NULL)."""
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        sql = per_user_cte_achievable_tc(tc, source="benchmark")
        assert "HAVING count(*) FILTER (WHERE d_i IS NOT NULL) >= 30" in sql

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_user_id_widening_comment_present(self, tc: TimeControlBucket) -> None:
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        sql = per_user_cte_achievable_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert "user_id widened per Phase 94.4 Pitfall 1" in block

    def test_source_mode_pooled_body_byte_identical(self) -> None:
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        bm = per_user_cte_achievable_tc("rapid", source="benchmark")
        su = per_user_cte_achievable_tc("rapid", source="single_user")
        assert bm == su


class TestPerUserCteSection2Tc:
    """``per_user_cte_score_gap_bucket_tc(tc, *, source, snapshot_date, bucket_label)``."""

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("bucket_label", _SCORE_GAP_BUCKETS)
    @pytest.mark.parametrize("source", _SOURCES)
    def test_emits_per_tc_predicate_for_all_buckets(
        self,
        tc: TimeControlBucket,
        bucket_label: Literal["conversion", "parity", "recovery"],
        source: Literal["benchmark", "single_user"],
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        sql = per_user_cte_score_gap_bucket_tc(tc, source=source, bucket_label=bucket_label)
        assert f"g.time_control_bucket = '{tc}'" in sql

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("bucket_label", _SCORE_GAP_BUCKETS)
    def test_per_user_values_projects_user_id_metric_value_n_games(
        self,
        tc: TimeControlBucket,
        bucket_label: Literal["conversion", "parity", "recovery"],
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        sql = per_user_cte_score_gap_bucket_tc(tc, source="benchmark", bucket_label=bucket_label)
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block), (
            f"per_user_values must project user_id for score_gap_bucket_tc({tc}, {bucket_label})"
        )
        assert "metric_value" in block
        assert "n_games" in block

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("bucket_label", _SCORE_GAP_BUCKETS)
    def test_emits_bucket_where_dispatch(
        self,
        tc: TimeControlBucket,
        bucket_label: Literal["conversion", "parity", "recovery"],
    ) -> None:
        """``WHERE bucket = '{bucket_label}'`` dispatch is f-stringed correctly."""
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        sql = per_user_cte_score_gap_bucket_tc(tc, source="benchmark", bucket_label=bucket_label)
        assert f"WHERE bucket = '{bucket_label}'" in sql

    def test_recovery_branch_returns_non_empty_sql(self) -> None:
        """bucket_label='recovery' on per_user_cte_score_gap_bucket_tc emits valid SQL.

        The recovery rows are produced by the existing gap_rows CASE
        classification (entry_eval_mate < 0 user-color signed OR
        entry_eval_cp * sign <= -100). The widening is purely at the Literal
        type level + the bucket WHERE-clause dispatch.
        """
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        sql = per_user_cte_score_gap_bucket_tc("blitz", source="benchmark", bucket_label="recovery")
        assert sql
        assert "WHERE bucket = 'recovery'" in sql

    @pytest.mark.parametrize("bucket_label", _SCORE_GAP_BUCKETS)
    def test_source_mode_pooled_body_byte_identical(
        self, bucket_label: Literal["conversion", "parity", "recovery"]
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        bm = per_user_cte_score_gap_bucket_tc(
            "blitz", source="benchmark", bucket_label=bucket_label
        )
        su = per_user_cte_score_gap_bucket_tc(
            "blitz", source="single_user", bucket_label=bucket_label
        )
        assert bm == su


class TestUserIdWideningNewBuilders:
    """The 4 new per-TC builders all project user_id.

    This class covers the new builders explicitly so a regression in any
    one is caught even if the per-builder test classes above are restructured.
    Parametrized: 4 new builders × 4 TCs = 16 cells.
    """

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_score_gap_tc_user_id(self, tc: TimeControlBucket) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_tc

        sql = per_user_cte_score_gap_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block)

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    def test_achievable_tc_user_id(self, tc: TimeControlBucket) -> None:
        from app.services.canonical_slice_sql import per_user_cte_achievable_tc

        sql = per_user_cte_achievable_tc(tc, source="benchmark")
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block)

    @pytest.mark.parametrize("tc", _NEW_PER_TC_TCS)
    @pytest.mark.parametrize("bucket_label", _SCORE_GAP_BUCKETS)
    def test_score_gap_bucket_tc_user_id(
        self,
        tc: TimeControlBucket,
        bucket_label: Literal["conversion", "parity", "recovery"],
    ) -> None:
        from app.services.canonical_slice_sql import per_user_cte_score_gap_bucket_tc

        sql = per_user_cte_score_gap_bucket_tc(tc, source="benchmark", bucket_label=bucket_label)
        block = _per_user_values_block(sql)
        assert re.search(r"SELECT\s+user_id\s*,", block)


# ---------------------------------------------------------------------------
# Blend-mode SQL builder tests.
#
# Tests A1-A8 cover the new blend=True mode and the byte-identical regression
# guard for the non-blend path (cohort-CDF call path).
# ---------------------------------------------------------------------------


class TestPerUserCteMedianAnchorBlendMode:
    """blend=True SQL builder tests."""

    def test_a1_non_blend_byte_identical_to_baseline(self) -> None:
        """A1 (BYTE-IDENTICAL regression guard): non-blend SQL is byte-for-byte identical
        to the captured baseline.

        Regression guard for the cohort-CDF benchmark-side call path. Any
        drift in the non-blend code path (whitespace, column reorder, helper
        extraction) trips this test. The baseline was captured before blend
        mode was added and pinned as a module-level constant; the
        byte-identical comparison ensures the regression guard is anchored to
        actual production code, not a hand-reconstruction from memory.
        """
        actual = per_user_cte_median_anchor("rapid", source="benchmark")
        assert actual == _BASELINE_PER_USER_CTE_MEDIAN_ANCHOR_RAPID_BENCHMARK, (
            f"Non-blend SQL drifted from baseline.\n"
            f"---ACTUAL---\n{actual}\n"
            f"---BASELINE---\n{_BASELINE_PER_USER_CTE_MEDIAN_ANCHOR_RAPID_BENCHMARK}"
        )
        # Belt-and-braces: the legacy shape MUST stay 3-column and MUST NOT
        # contain blend-mode markers.
        assert "n_chesscom_games" not in actual
        assert "chesscom_conversion_lookup" not in actual

    def test_a2_blend_true_emits_chesscom_conversion_lookup_cte(self) -> None:
        """A2: blend=True emits a chesscom_conversion_lookup CTE."""
        sql = per_user_cte_median_anchor("rapid", source="single_user", blend=True)
        assert "chesscom_conversion_lookup" in sql, (
            "blend=True SQL must include chesscom_conversion_lookup CTE"
        )

    def test_a3_blend_true_emits_all_four_new_output_columns(self) -> None:
        """A3: blend=True emits all 4 new output columns in per_user_anchor CTE."""
        sql = per_user_cte_median_anchor("blitz", source="single_user", blend=True)
        anchor_idx = sql.find("per_user_anchor AS")
        assert anchor_idx != -1, "per_user_anchor CTE missing in blend=True SQL"
        block = sql[anchor_idx:]
        assert "n_chesscom_games" in block, "n_chesscom_games missing from per_user_anchor"
        assert "n_lichess_games" in block, "n_lichess_games missing from per_user_anchor"
        assert "chesscom_median_native" in block, "chesscom_median_native missing"
        assert "lichess_median_native" in block, "lichess_median_native missing"

    def test_a4_blend_true_emits_platform_tag_filter_clauses(self) -> None:
        """A4: blend=True emits count(*) FILTER (WHERE platform_tag = ...) for both platforms."""
        sql = per_user_cte_median_anchor("bullet", source="single_user", blend=True)
        assert "count(*) FILTER (WHERE platform_tag = 'chesscom')" in sql, (
            "chess.com game-count FILTER clause missing in blend=True SQL"
        )
        assert "count(*) FILTER (WHERE platform_tag = 'lichess')" in sql, (
            "lichess game-count FILTER clause missing in blend=True SQL"
        )

    def test_a5_blend_true_with_platform_raises_value_error(self) -> None:
        """A5: blend=True and platform='lichess' raises ValueError (mutual exclusion)."""
        with pytest.raises(ValueError, match="blend=True is mutually exclusive"):
            per_user_cte_median_anchor(
                "rapid", source="single_user", platform="lichess", blend=True
            )

    def test_a6_chesscom_conversion_values_sql_includes_known_snapshot_row(self) -> None:
        """A6 (snapshot-row assertion): _chesscom_conversion_values_sql('rapid') includes
        a VALUES row from composed_chesscom_to_lichess_grid('rapid', 'rapid').

        The rapid table is keyed on NATIVE chess.com RAPID
        ratings (not chess.com Blitz anchors), so the row is read dynamically
        from the composed grid. The test self-updates if the snapshot or grid
        step changes.
        """
        grid = composed_chesscom_to_lichess_grid("rapid", "rapid")
        assert grid, "composed grid for ('rapid','rapid') is empty"
        # Pick a mid-range row so the assertion is stable against edge-trimming.
        native, equiv = grid[len(grid) // 2]
        sql_fragment = _chesscom_conversion_values_sql("rapid")
        assert f"({native}, {equiv})" in sql_fragment, (
            f"Expected native-rapid-keyed row ({native}, {equiv}) in rapid VALUES "
            f"table; got: {sql_fragment[:200]}"
        )

    def test_a7_blend_true_having_clause_on_pooled_count(self) -> None:
        """A7: blend=True HAVING clause floors on the POOLED count (not per-platform)."""
        sql = per_user_cte_median_anchor("classical", source="single_user", blend=True)
        # The HAVING clause must gate on count(*) applied to the combined pool,
        # not on n_chesscom_games or n_lichess_games individually.
        assert f"HAVING count(*) >= {MEDIAN_ANCHOR_MIN_GAMES}" in sql, (
            f"HAVING count(*) >= {MEDIAN_ANCHOR_MIN_GAMES} missing from blend=True SQL"
        )
        assert "HAVING count(*) >= 30" in sql  # belt-and-braces constant lock

    def test_a8_blend_true_contains_daily_classical_drop(self) -> None:
        """A8: blend=True SQL contains the Daily-classical drop (time_control_str LIKE '1/%')."""
        sql = per_user_cte_median_anchor("classical", source="single_user", blend=True)
        assert "g.platform = 'chess.com'" in sql, (
            "Daily drop chess.com clause missing from blend=True SQL"
        )
        assert "time_control_str LIKE '1/%'" in sql, (
            "Daily LIKE '1/%' filter missing from blend=True SQL"
        )


# ---------------------------------------------------------------------------
# Rate builder tests.
#
# These tests import per_user_cte_conv_rate_tc, per_user_cte_parity_rate_tc,
# per_user_cte_recovery_rate_tc and MINIMUM_RATE_BUCKET_SPANS from
# app.services.canonical_slice_sql via deferred imports inside each test method.
# ---------------------------------------------------------------------------


class TestConvRateTcBuilder:
    """per_user_cte_conv_rate_tc floor and source-parity."""

    def test_per_user_cte_conv_rate_tc_floor(self) -> None:
        """Conversion rate builder must emit a HAVING clause gating on MINIMUM_RATE_BUCKET_SPANS."""
        from app.services.canonical_slice_sql import MINIMUM_RATE_BUCKET_SPANS
        from app.services.canonical_slice_sql import per_user_cte_conv_rate_tc

        sql = per_user_cte_conv_rate_tc("rapid", source="benchmark")
        assert f">= {MINIMUM_RATE_BUCKET_SPANS}" in sql, (
            f"conversion rate builder must include HAVING count >= {MINIMUM_RATE_BUCKET_SPANS} "
            f"(SC-1 inclusion floor)"
        )

    def test_per_user_cte_conv_rate_tc_source_parity(self) -> None:
        """Benchmark and single_user paths must produce byte-identical SQL bodies.

        The cohort difference lives entirely in selected_users_cte; the pooled
        body is identical for both sources (``_ = source`` idiom). Drift between
        the two paths is structurally impossible once this test passes.
        """
        from app.services.canonical_slice_sql import per_user_cte_conv_rate_tc

        sql_benchmark = per_user_cte_conv_rate_tc("rapid", source="benchmark")
        sql_single = per_user_cte_conv_rate_tc("rapid", source="single_user")
        assert sql_benchmark == sql_single, (
            "per_user_cte_conv_rate_tc: benchmark and single_user SQL must be byte-identical "
            "(cohort difference lives in selected_users_cte, not the pooled body — SC-2)"
        )

    def test_per_user_cte_conv_rate_tc_metric_value_formula(self) -> None:
        """per_user_values must project (user_id, metric_value, n_games) with wins/spans."""
        from app.services.canonical_slice_sql import per_user_cte_conv_rate_tc

        sql = per_user_cte_conv_rate_tc("bullet", source="benchmark")
        # user_id projection — mandatory for the cohort-CDF JOIN
        assert "user_id" in sql, "per_user_values must project user_id (Pitfall 1)"
        # metric_value must be wins / spans (conversion = only wins count)
        assert "metric_value" in sql, "per_user_values must alias metric_value"
        assert "n_games" in sql, "per_user_values must alias n_games"
        # division formula: wins over total conversion spans
        assert "/" in sql, "conversion rate formula must contain a division"


class TestParityRateTcBuilder:
    """per_user_cte_parity_rate_tc floor and source-parity."""

    def test_per_user_cte_parity_rate_tc_floor(self) -> None:
        """Parity rate builder must emit a HAVING clause gating on MINIMUM_RATE_BUCKET_SPANS."""
        from app.services.canonical_slice_sql import MINIMUM_RATE_BUCKET_SPANS
        from app.services.canonical_slice_sql import per_user_cte_parity_rate_tc

        sql = per_user_cte_parity_rate_tc("blitz", source="benchmark")
        assert f">= {MINIMUM_RATE_BUCKET_SPANS}" in sql, (
            f"parity rate builder must include HAVING count >= {MINIMUM_RATE_BUCKET_SPANS} "
            f"(SC-1 inclusion floor)"
        )

    def test_per_user_cte_parity_rate_tc_source_parity(self) -> None:
        """Benchmark and single_user paths must produce byte-identical SQL bodies."""
        from app.services.canonical_slice_sql import per_user_cte_parity_rate_tc

        sql_benchmark = per_user_cte_parity_rate_tc("blitz", source="benchmark")
        sql_single = per_user_cte_parity_rate_tc("blitz", source="single_user")
        assert sql_benchmark == sql_single, (
            "per_user_cte_parity_rate_tc: benchmark and single_user SQL must be byte-identical "
            "(cohort difference lives in selected_users_cte, not the pooled body — SC-2)"
        )

    def test_per_user_cte_parity_rate_tc_metric_value_formula(self) -> None:
        """per_user_values must project (user_id, metric_value, n_games) with chess-score formula."""
        from app.services.canonical_slice_sql import per_user_cte_parity_rate_tc

        sql = per_user_cte_parity_rate_tc("rapid", source="benchmark")
        assert "user_id" in sql, "per_user_values must project user_id (Pitfall 1)"
        assert "metric_value" in sql, "per_user_values must alias metric_value"
        assert "n_games" in sql, "per_user_values must alias n_games"
        # parity rate = (wins + 0.5 * draws) / spans — formula must include 0.5
        assert "0.5" in sql, "parity rate formula must contain 0.5 draw weight"


class TestRecoveryRateTcBuilder:
    """per_user_cte_recovery_rate_tc floor and source-parity."""

    def test_per_user_cte_recovery_rate_tc_floor(self) -> None:
        """Recovery rate builder must emit a HAVING clause gating on MINIMUM_RATE_BUCKET_SPANS."""
        from app.services.canonical_slice_sql import MINIMUM_RATE_BUCKET_SPANS
        from app.services.canonical_slice_sql import per_user_cte_recovery_rate_tc

        sql = per_user_cte_recovery_rate_tc("classical", source="benchmark")
        assert f">= {MINIMUM_RATE_BUCKET_SPANS}" in sql, (
            f"recovery rate builder must include HAVING count >= {MINIMUM_RATE_BUCKET_SPANS} "
            f"(SC-1 inclusion floor)"
        )

    def test_per_user_cte_recovery_rate_tc_source_parity(self) -> None:
        """Benchmark and single_user paths must produce byte-identical SQL bodies."""
        from app.services.canonical_slice_sql import per_user_cte_recovery_rate_tc

        sql_benchmark = per_user_cte_recovery_rate_tc("classical", source="benchmark")
        sql_single = per_user_cte_recovery_rate_tc("classical", source="single_user")
        assert sql_benchmark == sql_single, (
            "per_user_cte_recovery_rate_tc: benchmark and single_user SQL must be byte-identical "
            "(cohort difference lives in selected_users_cte, not the pooled body — SC-2)"
        )

    def test_per_user_cte_recovery_rate_tc_metric_value_formula(self) -> None:
        """per_user_values must project (user_id, metric_value, n_games) with saves formula."""
        from app.services.canonical_slice_sql import per_user_cte_recovery_rate_tc

        sql = per_user_cte_recovery_rate_tc("bullet", source="benchmark")
        assert "user_id" in sql, "per_user_values must project user_id (Pitfall 1)"
        assert "metric_value" in sql, "per_user_values must alias metric_value"
        assert "n_games" in sql, "per_user_values must alias n_games"
        # recovery rate = (wins + draws) / spans — both wins and draws count as saves
        assert "/" in sql, "recovery rate formula must contain a division"


# ---------------------------------------------------------------------------
# Golden SHA-256 of every EXISTING canonical builder.
#
# Captured before the on-read ranked slice was added to canonical_slice_sql.py. The
# existing source-mode parity tests only assert benchmark == single_user, so an
# edit applied to both sides would pass them. This golden catches that: the
# on-read ranked slice and the persisted Stage A/B percentiles must keep
# ranking the exact same SQL text. The benchmark side is guarded separately by
# tests/scripts/test_gen_global_percentile_cdf_unchanged.py.
#
# If this test fails after an intentional builder change, the change also moves
# the persisted-percentile basis: regenerate the percentiles, do not just
# refresh the hashes.
#
# Hashes refreshed 2026-10-31 for the 1000-game cap; persisted percentiles regenerated
# by scripts/archive/recompute_capped_user_percentiles.py.
# Hashes refreshed 2026-12-10 (Phase 281): the endgame entry builders read the eval of the
# entry POSITION (the row before it). Percentiles regenerated in the Phase 281 prod leg.
# Hashes refreshed 2027-01-02 (Phase 293 D-07): games from a custom start position left out.
# The persisted percentiles of the affected users (about 110) follow at their next import.
# ---------------------------------------------------------------------------

_GOLDEN_BUILDER_SHA256: dict[str, str] = {
    "selected_users:single_user": "c5ed50e945e737aaa1fe18b6440ec226f8f21d907febd9fbdfb2661f8329e58f",
    "recent_capped:bullet": "680217266349567bc79c80aeec94c91037432a2dd0bc4ddea0fe0ba5a6caac73",
    "score_gap_tc:bullet": "0319285fcaccdea579c475e3a50f8c544253843ef05de47614b313c73d575a7b",
    "achievable_tc:bullet": "804537d20628642e1756af2f8c19b7b98b5a3c2484d24d9c0363d9b8d698ad3d",
    "conv_rate_tc:bullet": "875fc096e0b95fd6c2892ab8e7d0ecfd77faea1c156819634dc6c9104d10f005",
    "parity_rate_tc:bullet": "631ef2fa218280d509dabb04e4fc2fb67ea952c29d2785da9672e48b6b576746",
    "recovery_rate_tc:bullet": "78520dcaf50508464f4390322d588a3536b73d5426489ed37033f85ea75c2a95",
    "time_pressure_score_gap:bullet": "2b1b365903d4721cb516a53b59a9d0401409db3993389ea7a6d9599ec3648bba",
    "clock_gap:bullet": "f2dea1f1f95556a32db7f1c1a2cbbbb2b3db077d6be5498fd96304be518b5710",
    "net_flag_rate:bullet": "baf3383ef450d12d036def5dbba29b16dd271dace1503e2e0481e67b3b584968",
    "score_gap_bucket_conversion_tc:bullet": "1de75fd1eccb568fb23f12b6d2b14edab26bef21fe3a7fd985a0b047ff883780",
    "score_gap_bucket_parity_tc:bullet": "971bb0c7b08a82cc5b70edd45f808d3c3264b3b427ef32c06d3b54e4664b7801",
    "score_gap_bucket_recovery_tc:bullet": "7c7acfb46ff2e83d363b8499a595be2d49aa9c8cbe43cb018221fc4bc4c5a213",
    "median_anchor_blend:bullet": "2e104a01e124420f48140dae2cdc8559482d396de8083d72d35cc7e5ccef7155",
    "recent_capped:blitz": "d62f2ec73536b913e8b8135582781c5c94242c70fa7e8ee35b8d8b85fc311b49",
    "score_gap_tc:blitz": "4cdfecbd1d54fbf71c17152457c89803f20cb89427269ef85077fca3b77389b1",
    "achievable_tc:blitz": "d7fdf7b8a7d870afcb095c7dbdf4f94ecb23ce04fc7ae3980006a2aec44623f5",
    "conv_rate_tc:blitz": "d5ce7fa56a2bc99de61a636b55877744bcabdfb74c2afaf48d86e1ed575f501d",
    "parity_rate_tc:blitz": "ebe3ffaf460ae880df489711d9f58547806b4a66cafe6cd1bc3e1c3867d2fbcb",
    "recovery_rate_tc:blitz": "856c0266e364c1afdb9ce054e0110893766b5fc536f6b30207006ccbbc542bce",
    "time_pressure_score_gap:blitz": "87a2a8ceec2bcff98c2a81befe66c1f7367c865ce11763dc9b49b88ceada93f8",
    "clock_gap:blitz": "7b73f85e2f3813ebb546eec2cff1ef6d4ba0f586ff899ccf481f840b7f385b44",
    "net_flag_rate:blitz": "1acdcd3f708bcdde0ce63d6aea8c72b55806c7a442bf9ac7fa503c6ebfde731f",
    "score_gap_bucket_conversion_tc:blitz": "8b054df9d715294faca0796356b8fd03b7f772966d8562018809dec1a16cfa2e",
    "score_gap_bucket_parity_tc:blitz": "fdde4b490864c222c8051f985d3b3cbbcd1b91fa8a5dba6c61806ecafbb4f013",
    "score_gap_bucket_recovery_tc:blitz": "21f07b6c408a9b98764b699c165789a1ad065c23adb556d67068854b5a7a0812",
    "median_anchor_blend:blitz": "32726fcd20641c740dc5efc5e2ae0f62cf7798a241727701019d3ed6a6786bc4",
    "recent_capped:rapid": "58acec69fb7fd8a262bec83b9ce37863136f6bf7ac00677739b045ba741fa7ef",
    "score_gap_tc:rapid": "25532823b73b7731d4c6500e085fec5f9d7340be8bdd3881ce40bbea9708de05",
    "achievable_tc:rapid": "d03373a0c8181ef4f33e71f571284ce8f1cd5ce469b6c6ee8626a2fb740995b5",
    "conv_rate_tc:rapid": "a33d05069b24432a5de6a2090e3208f4329afb0056745a5ba736d3b1fc2ea0b9",
    "parity_rate_tc:rapid": "2ced4f6f7b7af5b8f977933f94f2115d1770495e811727ddd4c7b11385ab43b6",
    "recovery_rate_tc:rapid": "d8669fecb8c1a63f280511c58d6d6ee29dbecbae217238b50a32394f17c0672e",
    "time_pressure_score_gap:rapid": "fd6db2f8cb92292509d8276c47999fecbfc08076bab9c21b4333f967863e57ac",
    "clock_gap:rapid": "8dac57779cc13ed04387cff1719ccb26120c19f138b07b90abbcbefe6c3d5238",
    "net_flag_rate:rapid": "3c6acff306cfbbaf94abf5c1b5776b56a54b1a874725ea5d1d654900d4892dc5",
    "score_gap_bucket_conversion_tc:rapid": "c3b763abbb9e1c625e38f9d126d63bb3ba87884f520341e33641c8c4c0047031",
    "score_gap_bucket_parity_tc:rapid": "103e503050470090a953f1370d75c9c6cbcd2d7ae524121fd98f80c82d0df751",
    "score_gap_bucket_recovery_tc:rapid": "947a50e5dda42d1ec24f2ac33e4b271108b8bdbab7ac9a27095666c15fbc4516",
    "median_anchor_blend:rapid": "bd08033a343ce11e84ecaf2b2037de9d4ada184dc85a9007f9a24319443cdf79",
    "recent_capped:classical": "64ee07964b67f611101ee0f11ba7d2605ec19e5626a60bb5e6a9cdb6680122b4",
    "score_gap_tc:classical": "44896100fbbc586ef2af0089593949b9558bc7a5c30c9f8fb9d9935a5b16a140",
    "achievable_tc:classical": "ad256112703b7fbf62d93750f55b3afe9f927ccaf59b0db18ebeeb88f6c2515c",
    "conv_rate_tc:classical": "c5a28e636083cf77b9b1d25aa0328660c804102a4bcca6b759326f69b502171d",
    "parity_rate_tc:classical": "6c4061f1b24cc93851667386648102516ed612de61da9b679270e616fa029067",
    "recovery_rate_tc:classical": "a7d0e40a87240f8e26f17c4a188f6c3d982a0dcbc8b38391ffa4cf580536e8e2",
    "time_pressure_score_gap:classical": "ab4f8ace0e24e74cd745830b6654cbd70b62aefef8d05db4b8ec0080c2c77a97",
    "clock_gap:classical": "83ad80894990ecd7bfcae967ac5a7b39eb12af55c87a5dcc68ac125c9c096c8d",
    "net_flag_rate:classical": "25849062a9d19aa9e6918582596bd0d22cbcced9186d3ab3df23467b97abd3e8",
    "score_gap_bucket_conversion_tc:classical": "59e73efb12f9093475dd093ecfd9442bdf4593216a2348e6c8d4098c4278ef45",
    "score_gap_bucket_parity_tc:classical": "f03d7a8ea830932f9d5394f8bcf703fc549e3c46e2f524a0e222fd4f65013cdf",
    "score_gap_bucket_recovery_tc:classical": "86a2d4b8392b05a7e62a5ecd442e804c88c5bf1ab09cd2e545ef6e415b76cdff",
    "median_anchor_blend:classical": "4099f7b87f460af26c7dc3955720fb3bc1b300524cf80926b7c21351746ff8bf",
}


def _current_builder_sha256() -> dict[str, str]:
    """Recompute the golden dict from the live builders (same labels as the constant)."""
    import hashlib

    from app.services import canonical_slice_sql as c

    def digest(sql: str) -> str:
        return hashlib.sha256(sql.encode()).hexdigest()

    tcs: tuple[TimeControlBucket, ...] = ("bullet", "blitz", "rapid", "classical")
    bucket_labels: tuple[Literal["conversion", "parity", "recovery"], ...] = (
        "conversion",
        "parity",
        "recovery",
    )
    out: dict[str, str] = {
        "selected_users:single_user": digest(c.selected_users_cte(source="single_user"))
    }
    for tc in tcs:
        out[f"recent_capped:{tc}"] = digest(c._recent_capped_per_tc_cte(None, tc))
        simple_builders = {
            "score_gap_tc": c.per_user_cte_score_gap_tc,
            "achievable_tc": c.per_user_cte_achievable_tc,
            "conv_rate_tc": c.per_user_cte_conv_rate_tc,
            "parity_rate_tc": c.per_user_cte_parity_rate_tc,
            "recovery_rate_tc": c.per_user_cte_recovery_rate_tc,
            "time_pressure_score_gap": c.per_user_cte_time_pressure_score_gap,
            "clock_gap": c.per_user_cte_clock_gap,
            "net_flag_rate": c.per_user_cte_net_flag_rate,
        }
        for name, builder in simple_builders.items():
            out[f"{name}:{tc}"] = digest(builder(tc, source="single_user", snapshot_date=None))
        for label in bucket_labels:
            out[f"score_gap_bucket_{label}_tc:{tc}"] = digest(
                c.per_user_cte_score_gap_bucket_tc(
                    tc, source="single_user", snapshot_date=None, bucket_label=label
                )
            )
        out[f"median_anchor_blend:{tc}"] = digest(
            c.per_user_cte_median_anchor(tc, source="single_user", blend=True)
        )
    return out


def test_existing_builders_golden_sha256() -> None:
    """Every canonical builder that predates the ranked slice emits byte-identical SQL."""
    current = _current_builder_sha256()
    assert current.keys() == _GOLDEN_BUILDER_SHA256.keys()
    drifted = sorted(k for k, v in current.items() if v != _GOLDEN_BUILDER_SHA256[k])
    assert drifted == [], f"canonical builder SQL drifted from the golden baseline: {drifted}"


@pytest.mark.parametrize("tc", ["bullet", "blitz", "rapid", "classical"])
def test_ranked_games_sql_reuses_canonical_prelude(tc: TimeControlBucket) -> None:
    """ranked_games_sql composes the unchanged Stage A/B prelude and binds user_id."""
    sql = ranked_games_sql(tc)
    prelude = (
        "WITH "
        + selected_users_cte(source="single_user")
        + ",\n"
        + _recent_capped_per_tc_cte(None, tc)
    )
    assert sql.startswith(prelude)
    # user_id only through the bindparam seam: .bindparams must not raise.
    text(sql).bindparams(user_id=1)
