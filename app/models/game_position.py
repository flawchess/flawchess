from typing import Any, Optional

from sqlalchemy import (
    BigInteger,
    ForeignKeyConstraint,
    Index,
    PrimaryKeyConstraint,
    SmallInteger,
    String,
    Text,
    and_,
    text,
)
from sqlalchemy.sql.elements import ColumnElement
from sqlalchemy.dialects.postgresql import REAL
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base

# Opening-phase explorer depth cap.
#
# Value 28: ECO's named-position ceiling is 28 plies; only elite forcing lines
# (Najdorf Poisoned Pawn, Botvinnik Semi-Slav, Marshall) run deeper, and those
# live at ply 40-80 so no practical cutoff catches them. FlawChess openings.ply_count
# max = 36, but 28 covers the full ECO ceiling with headroom.
#
# COUPLING INVARIANT: this constant MUST equal:
#   1. The partial-index WHERE predicate on the three Zobrist hash indexes below
#      (postgresql_where=text(f"ply <= {MAX_EXPLORER_PLY}")).
#   2. The frontend explorer cap in frontend/src/lib/explorer.ts.
# If the explorer cap ever exceeds the index boundary, hash lookups for positions
# past the boundary silently miss the partial index.
MAX_EXPLORER_PLY: int = 28

# Opening-region boundary for the full-ply drain's cross-user full_hash dedup
# lookup. Intentionally tighter than MAX_EXPLORER_PLY.
#
# COUPLING INVARIANT: this constant MUST equal:
#   1. The partial-index WHERE predicate on ix_gp_full_hash_opening below
#      (postgresql_where=text(f"ply <= {DEDUP_MAX_PLY}")).
#   2. The drain-side boundary in app/services/eval_drain.py (which imports
#      this constant — _DEDUP_MAX_PLY is an alias, never a separate literal).
# If the drain boundary ever drifted above the index predicate, dedup lookups
# would silently stop using the partial index — the same failure mode the
# MAX_EXPLORER_PLY invariant above guards against.
DEDUP_MAX_PLY: int = 20

# --- The stored eval convention (Phase 281, D-02) ---------------------------------------
#
# Row P describes position P (the position before move P). Its eval_cp / eval_mate hold the
# eval of the position AFTER move P, i.e. of position P+1 ("post-move"). So the eval of
# position Q lives on row Q-1, in every game: lichess %eval imports, the full pass, and the
# entry pass alike. Position 0 (the start position) has no row before it, so its eval is
# never stored and reads as NULL.
#
# Before Phase 281 the entry pass stored position P's eval on row P, and the entry readers
# read row P, so they judged the user one move after the phase began (DATA-GAPS #29). Every
# reader and writer of "the eval of position Q" goes through the helpers below, so the
# shift is named in one place.
EVAL_ROW_OFFSET: int = 1


def eval_row_ply(position_ply: int) -> int | None:
    """Ply of the row that stores the eval of the position at ``position_ply``.

    None for position 0: no row precedes the start position, so its eval is not stored.
    """
    if position_ply < EVAL_ROW_OFFSET:
        return None
    return position_ply - EVAL_ROW_OFFSET


def eval_row_on(row: Any, user_id: Any, game_id: Any, position_ply: Any) -> ColumnElement[bool]:
    """Join condition: ``row`` (a game_positions alias) stores the eval of position ``position_ply``.

    Use it in a LEFT JOIN so a position without a stored eval (position 0, or an eval not
    yet written) still yields its row with NULL evals. ``user_id`` lets the
    (user_id, game_id, ply) primary key serve the lookup.
    """
    return and_(
        row.user_id == user_id,
        row.game_id == game_id,
        row.ply == position_ply - EVAL_ROW_OFFSET,
    )


def eval_row_on_sql(row: str, user_id: str, game_id: str, position_ply: str) -> str:
    """Raw-SQL twin of ``eval_row_on`` for the text-SQL builders (canonical slices, benchmarks)."""
    return (
        f"{row}.user_id = {user_id} AND {row}.game_id = {game_id} "
        f"AND {row}.ply = {position_ply} - {EVAL_ROW_OFFSET}"
    )


def eval_of_position_lateral_sql(alias: str, user_id: str, game_id: str, position_ply: str) -> str:
    """Raw SQL ``LEFT JOIN LATERAL`` giving ``alias.eval_cp`` / ``alias.eval_mate`` of position ``position_ply``.

    One primary-key probe per outer row. LIMIT 1 is load-bearing although the key matches
    at most one row: without it Postgres pulls the subquery up into a plain join and, when
    it over-estimates the outer rows, hashes a scan of every position instead (measured
    11.7 s vs 0.8 s on prod, Phase 281 D-07). A position without a stored eval (position 0,
    or not evaluated yet) keeps its outer row with NULLs.
    """
    return (
        f"LEFT JOIN LATERAL (\n"
        f"    SELECT {alias}_row.eval_cp, {alias}_row.eval_mate FROM game_positions {alias}_row\n"
        f"    WHERE {eval_row_on_sql(f'{alias}_row', user_id, game_id, position_ply)}\n"
        f"    LIMIT 1\n"
        f"  ) {alias} ON true"
    )


class GamePosition(Base):
    __tablename__ = "game_positions"
    __table_args__ = (
        # Explicit PK in the prod/migration column order (user_id, game_id, ply).
        # Without this, SQLAlchemy infers PK order from the
        # mapped_column declaration order (game_id, user_id, ply), which drifts
        # from prod and any metadata-derived DDL / autogenerate diff.
        PrimaryKeyConstraint("user_id", "game_id", "ply", name="game_positions_pkey"),
        # Composite FK (game_id, user_id) -> games(id, user_id)
        # replaces the former per-column FKs (game_id -> games.id,
        # user_id -> users.id). Halves per-row FK trigger work on COPY import and
        # enforces that a position's denormalized user_id matches the owning game.
        # The chain to users stays intact via games.user_id -> users.id.
        ForeignKeyConstraint(
            ["game_id", "user_id"],
            ["games.id", "games.user_id"],
            ondelete="CASCADE",
            name="game_positions_game_user_fkey",
        ),
        # Composite indexes for "my pieces only" queries.
        # Partial WHERE ply <= MAX_EXPLORER_PLY: the explorer is hard-capped
        # at that depth, so no hash lookup ever targets a position past the boundary —
        # making the win unconditional. Migration: partial_index_hash_columns_at_ply28.
        Index(
            "ix_gp_user_white_hash",
            "user_id",
            "white_hash",
            postgresql_where=text(f"ply <= {MAX_EXPLORER_PLY}"),
        ),
        Index(
            "ix_gp_user_black_hash",
            "user_id",
            "black_hash",
            postgresql_where=text(f"ply <= {MAX_EXPLORER_PLY}"),
        ),
        # Covering index for next-moves aggregation queries.
        # Also serves (user_id, full_hash) prefix lookups — the narrower
        # ix_gp_user_full_hash was dropped as redundant (prod stats showed
        # this wider index handled the GROUP BY move_san aggregation via
        # index-only scans, while the narrow one's 132 scans/period could
        # safely fall back to the prefix of this index).
        # Partial WHERE ply <= MAX_EXPLORER_PLY — same rationale as above.
        Index(
            "ix_gp_user_full_hash_move_san",
            "user_id",
            "full_hash",
            "move_san",
            postgresql_where=text(f"ply <= {MAX_EXPLORER_PLY}"),
        ),
        # Covering index for endgame GROUP BY queries — enables index-only scans for the
        # span aggregation: GROUP BY game_id, endgame_class HAVING COUNT(ply) >= threshold.
        # INCLUDE(eval_cp, eval_mate) served the old entry-eval lookup
        # (array_agg(eval ORDER BY ply)[1] over the span rows). Since Phase 281 the entry
        # eval is on the row BEFORE the span (eval_row_on), read by a primary-key probe, so
        # the entry readers no longer use the INCLUDE columns; whether anything else
        # does, and dropping them (a migration), is left for later (Phase 281, Deferred).
        Index(
            "ix_gp_user_endgame_game",
            "user_id",
            "game_id",
            "endgame_class",
            "ply",
            postgresql_where=text("endgame_class IS NOT NULL"),
            postgresql_include=["eval_cp", "eval_mate"],
        ),
        # No ix_gp_user_game_ply: its (user_id, game_id, ply) key is covered by the
        # composite PK below.
        # Cross-user dedup index for opening-region full_hash lookups.
        # No user_id column — the drain's dedup query is cross-user.
        # Predicate interpolates DEDUP_MAX_PLY (coupling invariant — see the
        # constant's comment above); intentionally tighter than MAX_EXPLORER_PLY (28)
        # and distinct from the user-scoped indexes.
        Index(
            "ix_gp_full_hash_opening",
            "full_hash",
            postgresql_where=text(f"ply <= {DEDUP_MAX_PLY}"),
        ),
    )

    # Natural composite PK: (user_id, game_id, ply), no surrogate `id` column. The key is
    # provably unique (one row per user/game/half-move).
    # The SQLAlchemy identity map keys rows on the 3-tuple.
    # PK + FK are declared at table level in __table_args__;
    # index=True on game_id keeps ix_game_positions_game_id (backs the cascade).
    game_id: Mapped[int] = mapped_column(nullable=False, index=True)
    user_id: Mapped[int] = mapped_column(nullable=False)  # denormalized for query perf
    ply: Mapped[int] = mapped_column(
        SmallInteger, nullable=False
    )  # half-move number (0 = initial), max ~600

    # Zobrist hashes — explicit BIGINT for 64-bit values
    full_hash: Mapped[int] = mapped_column(BigInteger, nullable=False)
    white_hash: Mapped[int] = mapped_column(BigInteger, nullable=False)
    black_hash: Mapped[int] = mapped_column(BigInteger, nullable=False)

    # SAN of the move played FROM this position (leading to ply+1); None on final position
    move_san: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)

    # Clock seconds remaining from %clk PGN annotation; None if not present or final position
    # REAL (4 bytes) instead of DOUBLE PRECISION (8 bytes)
    clock_seconds: Mapped[float | None] = mapped_column(REAL, nullable=True)

    # No material_count, material_signature, material_imbalance,
    # has_opposite_color_bishops, piece_count, backrank_sparse or mixedness columns:
    # they were write-only (computed at import, never read by a serving query).
    # The derived columns below (endgame_class, phase) are still computed in-memory at
    # import time (position_classifier.py) from the same values, then persisted.

    # Lichess Divider.scala phase classification: 0=opening, 1=middlegame, 2=endgame.
    # Nullable: populated at import; historical rows were backfilled once.
    # Invariant: phase=2 ⟺ endgame_class IS NOT NULL.
    phase: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)

    # Per-ply engine eval: lichess %eval for lichess-analyzed games, otherwise our
    # Stockfish drain. NULL until evaluated.
    eval_cp: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    eval_mate: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)

    # PV[0] UCI best move for every evaluated position.
    # 4 chars normal (e.g. "e2e4") / 5 chars promotion (e.g. "e7e8q").
    # Written by the full-ply drain alongside eval_cp/eval_mate (zero extra engine cost).
    # Transplanted via full_hash dedup in the opening region (ply <= DEDUP_MAX_PLY),
    # exactly like eval_cp — safe because best_move is a property of the pre-move position.
    best_move: Mapped[Optional[str]] = mapped_column(String(5), nullable=True)
    # ~12-ply UCI refutation line (space-joined), stored only at the position
    # AFTER each flawed move (ply = flaw_ply + 1). This is the refutation line
    # consumed by the tactic-motif classifier. NULL for non-flaw positions.
    pv: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Endgame class: SmallInteger IntEnum (1-6), NULL for non-endgame positions.
    # 1=rook, 2=minor_piece, 3=pawn, 4=queen, 5=mixed, 6=pawnless.
    # Computed from material_signature at import time (see endgame_service.classify_endgame_class).
    # SmallInteger for fastest GROUP BY, 2 bytes per row.
    endgame_class: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)

    game: Mapped["Game"] = relationship(back_populates="positions")  # ty: ignore[unresolved-reference]
