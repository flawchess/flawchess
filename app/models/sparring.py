"""ORM models of Sparring (Phase 288, SEED-261204-eji): a scored thinking routine over a live bot game.

- `sparring_games`: one row per started game, with its settings, the local day it belongs to, whether it
  counts on the boards (fixed at the start), and how it ended.
- `sparring_turns`: one row per turn of the player that has a routine: the position's grade (the
  answer key, never sent before the answer), what the player answered and played, and the points.
- `sparring_belts`: one row per belt a player earned on a row of bots (Phase 291).

The finished game itself is an ordinary bot game in `games`, linked by `game_id`.
"""

from __future__ import annotations

import datetime
from typing import Any

from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, REAL
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base
from app.services.train_scheduler import SPARRING_GAMES_PER_DAY_MAX

GAME_STATUSES: tuple[str, ...] = ("open", "finished", "abandoned")
GAME_OUTCOMES: tuple[str, ...] = ("win", "loss", "draw")
BANK_REASONS: tuple[str, ...] = ("decided", "limit")
UNCLEAR_REASONS: tuple[str, ...] = ("engine_only", "maia_cut", "node_cap")
# The rows of bots (`RUNGS` in `personaRegistry.ts`): ids that stay when the bots' labels move.
BELT_RUNGS: tuple[int, ...] = (600, 800, 1000, 1200, 1400, 1500, 1600, 1700, 1800)
# The belts to earn, from the lowest to the highest. White, which everyone starts with, is not stored.
BELTS: tuple[str, ...] = (
    "yellow",
    "orange",
    "green",
    "blue",
    "purple",
    "red",
    "brown",
    "black",
)


def _in(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN (" + ", ".join(f"'{value}'" for value in values) + ")"


class SparringGame(Base):
    """One started Sparring game. It uses a slot of its day from the start (D7, D-51)."""

    __tablename__ = "sparring_games"
    __table_args__ = (
        UniqueConstraint("user_id", "game_uuid", name="uq_sparring_games_user_uuid"),
        CheckConstraint(_in("status", GAME_STATUSES), name="ck_sparring_games_status"),
        CheckConstraint(
            f"outcome IS NULL OR {_in('outcome', GAME_OUTCOMES)}", name="ck_sparring_games_outcome"
        ),
        CheckConstraint(
            f"bank_reason IS NULL OR {_in('bank_reason', BANK_REASONS)}",
            name="ck_sparring_games_bank_reason",
        ),
        CheckConstraint(
            "(bank_reason IS NULL) = (banked_at_ply IS NULL)", name="ck_sparring_games_banked"
        ),
        # A finished game has an end; an open or abandoned one has none.
        CheckConstraint(
            "(status = 'finished') = (finished_at IS NOT NULL) "
            "AND (status = 'finished') = (outcome IS NOT NULL)",
            name="ck_sparring_games_finished",
        ),
        CheckConstraint(
            "check_threat OR check_critical OR check_blunder", name="ck_sparring_games_some_check"
        ),
        CheckConstraint(
            f"goal_at_start BETWEEN 1 AND {SPARRING_GAMES_PER_DAY_MAX}",
            name="ck_sparring_games_goal_at_start",
        ),
        # Only a game that counts to the goal can complete a day.
        CheckConstraint(
            "NOT completes_day OR counts_to_goal", name="ck_sparring_games_completes_day"
        ),
        Index("ix_sparring_games_user_date", "user_id", "session_date"),
        Index(
            "uq_sparring_games_user_open",
            "user_id",
            unique=True,
            postgresql_where=text("status = 'open'"),
        ),
        # One game completes a day; read by the streak and the reminder.
        Index(
            "uq_sparring_games_user_completed_day",
            "user_id",
            "session_date",
            unique=True,
            postgresql_where=text("completes_day"),
        ),
        Index(
            "uq_sparring_games_game",
            "game_id",
            unique=True,
            postgresql_where=text("game_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    # Minted by the client, the same as the stored bot game's (`games.platform_game_id`).
    game_uuid: Mapped[str] = mapped_column(String(36), nullable=False)
    # The Library game, once it is stored. SET NULL: the points stay when the game is deleted.
    game_id: Mapped[int | None] = mapped_column(
        ForeignKey("games.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(Text, nullable=False)
    # The player's local day at the start (D-19).
    session_date: Mapped[datetime.date] = mapped_column(Date, nullable=False)
    # D-51: the daily goal at the start. Above it, a game resigned too early gives its slot back.
    goal_at_start: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    user_is_white: Mapped[bool] = mapped_column(Boolean, nullable=False)
    persona_id: Mapped[str | None] = mapped_column(String(30), nullable=True)
    # The bot's label, as shown to the player.
    bot_rating: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # The player's Lichess rapid rating at the start (D-53), from imported games or else estimated from bot
    # games (`sparring_rating.py`); NULL without either.
    player_rating: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    tc_preset: Mapped[str] = mapped_column(String(50), nullable=False)
    check_threat: Mapped[bool] = mapped_column(Boolean, nullable=False)
    check_critical: Mapped[bool] = mapped_column(Boolean, nullable=False)
    check_blunder: Mapped[bool] = mapped_column(Boolean, nullable=False)
    live_feedback: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # D8, fixed at the start: whether the game counts on the Points and on the Score % board.
    counts_points: Mapped[bool] = mapped_column(Boolean, nullable=False)
    counts_score: Mapped[bool] = mapped_column(Boolean, nullable=False)
    # The game's moves as far as the server knows them, space-separated UCI. Turns are positions of it.
    moves: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # D10: from this turn on nothing is asked or scored.
    banked_at_ply: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    bank_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    outcome: Mapped[str | None] = mapped_column(Text, nullable=True)
    # D7: false for an unfinished game and for one the player resigned before move 10.
    counts_to_goal: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    # D7: set on the game that reached the day's goal, and kept when the goal is raised later.
    completes_day: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )
    started_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    finished_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Phase 291 D-02: when this win was judged for a belt, which happens once. NULL for a win still to be
    # judged, and for every game that is no win.
    belt_checked_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SparringBelt(Base):
    """A belt a player earned on a row of bots (Phase 291, SEED-261228-b3t). It is never taken away; the
    row's current belt is the highest one."""

    __tablename__ = "sparring_belts"
    __table_args__ = (
        UniqueConstraint("user_id", "rung", "belt", name="uq_sparring_belts_user_rung_belt"),
        CheckConstraint(
            f"rung IN ({', '.join(map(str, BELT_RUNGS))})", name="ck_sparring_belts_rung"
        ),
        CheckConstraint(_in("belt", BELTS), name="ck_sparring_belts_belt"),
        CheckConstraint("score BETWEEN 0 AND 100", name="ck_sparring_belts_score"),
        # One game raises a row by one colour at most.
        Index(
            "uq_sparring_belts_game",
            "sparring_game_id",
            unique=True,
            postgresql_where=text("sparring_game_id IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    rung: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    belt: Mapped[str] = mapped_column(Text, nullable=False)
    # The game's Score %, floored.
    score: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # SET NULL: the belt stays when its game goes.
    sparring_game_id: Mapped[int | None] = mapped_column(
        ForeignKey("sparring_games.id", ondelete="SET NULL"), nullable=True
    )
    earned_at: Mapped[datetime.datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # When its modal was shown.
    celebrated_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class SparringTurn(Base):
    """One turn of the player with a routine. Expected scores and evals are from the player's side."""

    __tablename__ = "sparring_turns"
    __table_args__ = (
        UniqueConstraint("sparring_game_id", "ply", name="uq_sparring_turns_game_ply"),
        CheckConstraint("ply >= 0", name="ck_sparring_turns_ply"),
        CheckConstraint(
            "verdict IS NULL OR verdict IN (0, 1, 2)", name="ck_sparring_turns_verdict"
        ),
        CheckConstraint(
            f"unclear_reason IS NULL OR {_in('unclear_reason', UNCLEAR_REASONS)}",
            name="ck_sparring_turns_unclear_reason",
        ),
        CheckConstraint("answer IS NULL OR answer IN (0, 1)", name="ck_sparring_turns_answer"),
        CheckConstraint(
            "(answer IS NOT NULL AND answer = 0) = (arrow_uci IS NOT NULL)",
            name="ck_sparring_turns_arrow",
        ),
        CheckConstraint(
            "threat_result IS NULL OR threat_result IN (0, 1, 2, 3, 4, 5, 7)",
            name="ck_sparring_turns_threat_result",
        ),
        CheckConstraint(
            "points_scored >= 0 AND points_scored <= points_possible",
            name="ck_sparring_turns_points",
        ),
        CheckConstraint(
            "(points_possible > 0) = (scored_at IS NOT NULL)", name="ck_sparring_turns_scored_at"
        ),
        # The weekly boards sum over the week.
        Index(
            "ix_sparring_turns_scored_at",
            "scored_at",
            postgresql_where=text("scored_at IS NOT NULL"),
        ),
    )

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    sparring_game_id: Mapped[int] = mapped_column(
        ForeignKey("sparring_games.id", ondelete="CASCADE"), nullable=False
    )
    # Moves played before this position (0-based ply of the player's move).
    ply: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    asks_threat: Mapped[bool] = mapped_column(Boolean, nullable=False)

    # --- The grade of the position. `graded_at` without `es` means that it failed. ---
    graded_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Wall time of the grading, the wait for a worker included (the latency the owner reads on prod).
    grade_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    es: Mapped[float | None] = mapped_column(REAL, nullable=True)
    eval_cp: Mapped[int | None] = mapped_column(Integer, nullable=True)
    eval_mate: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # The two best moves, `[{"uci": "e2e4", "es": 0.5312}, ...]`.
    top_moves: Mapped[list[Any] | None] = mapped_column(
        JSONB(none_as_null=True), nullable=True, default=None
    )
    # QuestionVerdict; NULL when no threat question is asked or its grading failed.
    verdict: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # Space-separated UCI: accepted arrows, smaller threats, and every graded first move.
    key_ucis: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    smaller_ucis: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    graded_ucis: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # Why the question counts as unclear: the drill would not ask for the threat, or the search was
    # capped before it found one (`sparring_grading.UnclearReason`).
    unclear_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    # The Threat Check rules the grade was made under (THREAT_RULES_VERSION).
    threat_rules_version: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    is_critical: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    critical_asked: Mapped[bool] = mapped_column(
        Boolean, nullable=False, server_default=text("false")
    )

    # --- What the player did. ---
    # AnswerKind: 0 arrow, 1 no threat.
    answer: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    arrow_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    answered_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # D2: the grade came too late, so the question is unscored.
    answer_void: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    # AnswerResult of the threat answer.
    threat_result: Mapped[int | None] = mapped_column(SmallInteger, nullable=True)
    # True: "one critical move". NULL: not asked, or the player moved without it.
    guessed_critical: Mapped[bool | None] = mapped_column(Boolean, nullable=True)
    move_uci: Mapped[str | None] = mapped_column(String(5), nullable=True)
    moved_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # D-67: the moves the player had on the board under confirmation and did not play, in order.
    taken_back: Mapped[str] = mapped_column(Text, nullable=False, server_default="")
    # D-67: time on the player's clock since the bot's move appeared, at each step. The clock stands
    # still while a verdict is awaited and in a hidden tab. NULL: no such step, or not reported.
    answer_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    guess_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    move_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    # Expected score the move cost against the best one.
    move_drop: Mapped[float | None] = mapped_column(REAL, nullable=True)

    # --- Points (`sparring_scoring.score_turn`). ---
    points_scored: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    points_possible: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    # When the player gave the last answer that scored: the week the points belong to (D-15).
    scored_at: Mapped[datetime.datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_at: Mapped[datetime.datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )


__all__ = [
    "BANK_REASONS",
    "BELTS",
    "BELT_RUNGS",
    "GAME_OUTCOMES",
    "GAME_STATUSES",
    "UNCLEAR_REASONS",
    "SparringBelt",
    "SparringGame",
    "SparringTurn",
]
