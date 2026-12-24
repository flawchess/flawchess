"""phase 288: Sparring (games, turns, daily goal, boards)

Phase 288 (SEED-261204-eji): a scored thinking routine over a live game against a bot, the fourth Train
mode.

- ``sparring_games`` and ``sparring_turns``: new tables, see ``app/models/sparring.py``.
- ``train_settings.sparring_games_per_day`` SMALLINT NOT NULL, server default 1 (D7: one game a day for
  everyone, existing users included). A constant default is a metadata-only ADD COLUMN. CHECK 0..3.
- ``ck_train_settings_some_mode_on`` becomes a four-way OR (never all modes at 0).
- ``train_settings.sparring_notice_from`` TIMESTAMPTZ NULL, stamped now() for existing non-guest rows: the
  launch notice. Guests and rows created later keep NULL.
- ``train_weekly_standings``: the board CHECK gains ``sparring_points`` and ``sparring_score``. Additive.

Downgrade is not data-preserving: the Sparring tables and medals go, and a user with every other mode
off goes back to 6 puzzles, since the old CHECK cannot hold their row.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: b7d9f1a3c5e8
Revises: e8b0c2d4f6a1
Create Date: 2026-12-24 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d9f1a3c5e8"
down_revision: Union[str, None] = "e8b0c2d4f6a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    """
    CREATE TABLE sparring_games (
        id SERIAL NOT NULL,
        user_id INTEGER NOT NULL,
        game_uuid VARCHAR(36) NOT NULL,
        game_id INTEGER,
        status TEXT NOT NULL,
        session_date DATE NOT NULL,
        user_is_white BOOLEAN NOT NULL,
        persona_id VARCHAR(30),
        bot_rating SMALLINT NOT NULL,
        player_rating SMALLINT,
        tc_preset VARCHAR(50) NOT NULL,
        check_threat BOOLEAN NOT NULL,
        check_critical BOOLEAN NOT NULL,
        check_blunder BOOLEAN NOT NULL,
        live_feedback BOOLEAN NOT NULL,
        counts_points BOOLEAN NOT NULL,
        counts_score BOOLEAN NOT NULL,
        moves TEXT DEFAULT '' NOT NULL,
        banked_at_ply SMALLINT,
        bank_reason TEXT,
        outcome TEXT,
        counts_to_goal BOOLEAN DEFAULT false NOT NULL,
        completes_day BOOLEAN DEFAULT false NOT NULL,
        started_at TIMESTAMP WITH TIME ZONE NOT NULL,
        finished_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (id),
        CONSTRAINT uq_sparring_games_user_uuid UNIQUE (user_id, game_uuid),
        CONSTRAINT ck_sparring_games_status CHECK (status IN ('open', 'finished', 'abandoned')),
        CONSTRAINT ck_sparring_games_outcome CHECK (outcome IS NULL OR outcome IN ('win', 'loss', 'draw')),
        CONSTRAINT ck_sparring_games_bank_reason CHECK (bank_reason IS NULL OR bank_reason IN ('decided', 'limit')),
        CONSTRAINT ck_sparring_games_banked CHECK ((bank_reason IS NULL) = (banked_at_ply IS NULL)),
        CONSTRAINT ck_sparring_games_finished CHECK ((status = 'finished') = (finished_at IS NOT NULL) AND (status = 'finished') = (outcome IS NOT NULL)),
        CONSTRAINT ck_sparring_games_some_check CHECK (check_threat OR check_critical OR check_blunder),
        CONSTRAINT ck_sparring_games_completes_day CHECK (NOT completes_day OR counts_to_goal),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(game_id) REFERENCES games (id) ON DELETE SET NULL
    )
    """,
    """
    CREATE INDEX ix_sparring_games_user_date ON sparring_games (user_id, session_date)
    """,
    """
    CREATE UNIQUE INDEX uq_sparring_games_game ON sparring_games (game_id) WHERE game_id IS NOT NULL
    """,
    """
    CREATE UNIQUE INDEX uq_sparring_games_user_completed_day ON sparring_games (user_id, session_date) WHERE completes_day
    """,
    """
    CREATE UNIQUE INDEX uq_sparring_games_user_open ON sparring_games (user_id) WHERE status = 'open'
    """,
    """
    CREATE TABLE sparring_turns (
        id BIGSERIAL NOT NULL,
        sparring_game_id INTEGER NOT NULL,
        ply SMALLINT NOT NULL,
        asks_threat BOOLEAN NOT NULL,
        graded_at TIMESTAMP WITH TIME ZONE,
        grade_ms INTEGER,
        es REAL,
        eval_cp INTEGER,
        eval_mate SMALLINT,
        top_moves JSONB,
        verdict SMALLINT,
        key_ucis TEXT DEFAULT '' NOT NULL,
        smaller_ucis TEXT DEFAULT '' NOT NULL,
        graded_ucis TEXT DEFAULT '' NOT NULL,
        unclear_reason TEXT,
        is_critical BOOLEAN,
        critical_asked BOOLEAN DEFAULT false NOT NULL,
        answer SMALLINT,
        arrow_uci VARCHAR(5),
        answered_at TIMESTAMP WITH TIME ZONE,
        answer_void BOOLEAN DEFAULT false NOT NULL,
        threat_result SMALLINT,
        guessed_critical BOOLEAN,
        move_uci VARCHAR(5),
        moved_at TIMESTAMP WITH TIME ZONE,
        move_drop REAL,
        points_scored SMALLINT DEFAULT '0' NOT NULL,
        points_possible SMALLINT DEFAULT '0' NOT NULL,
        scored_at TIMESTAMP WITH TIME ZONE,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_sparring_turns_game_ply UNIQUE (sparring_game_id, ply),
        CONSTRAINT ck_sparring_turns_ply CHECK (ply >= 0),
        CONSTRAINT ck_sparring_turns_verdict CHECK (verdict IS NULL OR verdict IN (0, 1, 2)),
        CONSTRAINT ck_sparring_turns_unclear_reason CHECK (unclear_reason IS NULL OR unclear_reason IN ('engine_only', 'maia_cut', 'node_cap')),
        CONSTRAINT ck_sparring_turns_answer CHECK (answer IS NULL OR answer IN (0, 1)),
        CONSTRAINT ck_sparring_turns_arrow CHECK ((answer IS NOT NULL AND answer = 0) = (arrow_uci IS NOT NULL)),
        CONSTRAINT ck_sparring_turns_threat_result CHECK (threat_result IS NULL OR threat_result IN (0, 1, 2, 3, 4, 5, 7)),
        CONSTRAINT ck_sparring_turns_points CHECK (points_scored >= 0 AND points_scored <= points_possible),
        CONSTRAINT ck_sparring_turns_scored_at CHECK ((points_possible > 0) = (scored_at IS NOT NULL)),
        FOREIGN KEY(sparring_game_id) REFERENCES sparring_games (id) ON DELETE CASCADE
    )
    """,
    """
    CREATE INDEX ix_sparring_turns_scored_at ON sparring_turns (scored_at) WHERE scored_at IS NOT NULL
    """,
    # --- train_settings ---
    "ALTER TABLE train_settings ADD COLUMN sparring_games_per_day SMALLINT NOT NULL DEFAULT 1",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_sparring "
    "CHECK (sparring_games_per_day BETWEEN 0 AND 3)",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_some_mode_on",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_some_mode_on "
    "CHECK (puzzles_per_session > 0 OR blunder_check_per_session > 0 "
    "OR threat_check_per_session > 0 OR sparring_games_per_day > 0)",
    "ALTER TABLE train_settings ADD COLUMN sparring_notice_from TIMESTAMP WITH TIME ZONE",
    # The notice is for existing real users only; guests and later rows keep NULL.
    """
    UPDATE train_settings AS ts
    SET sparring_notice_from = now()
    FROM users AS u
    WHERE u.id = ts.user_id AND u.is_guest IS NOT TRUE
    """,
    # --- train_weekly_standings ---
    "ALTER TABLE train_weekly_standings DROP CONSTRAINT ck_train_weekly_standings_board",
    "ALTER TABLE train_weekly_standings ADD CONSTRAINT ck_train_weekly_standings_board "
    "CHECK (board IN ('points', 'accuracy', 'blunder_check_points', 'blunder_check_score', "
    "'threat_check_points', 'threat_check_score', 'sparring_points', 'sparring_score'))",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DELETE FROM train_weekly_standings WHERE board IN ('sparring_points', 'sparring_score')",
    "ALTER TABLE train_weekly_standings DROP CONSTRAINT ck_train_weekly_standings_board",
    "ALTER TABLE train_weekly_standings ADD CONSTRAINT ck_train_weekly_standings_board "
    "CHECK (board IN ('points', 'accuracy', 'blunder_check_points', 'blunder_check_score', "
    "'threat_check_points', 'threat_check_score'))",
    "ALTER TABLE train_settings DROP COLUMN sparring_notice_from",
    "UPDATE train_settings SET puzzles_per_session = 6 "
    "WHERE puzzles_per_session = 0 AND blunder_check_per_session = 0 "
    "AND threat_check_per_session = 0",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_some_mode_on",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_some_mode_on "
    "CHECK (puzzles_per_session > 0 OR blunder_check_per_session > 0 "
    "OR threat_check_per_session > 0)",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_sparring",
    "ALTER TABLE train_settings DROP COLUMN sparring_games_per_day",
    "DROP TABLE sparring_turns",
    "DROP TABLE sparring_games",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
