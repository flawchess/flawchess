"""phase 282 threat check: train mode (settings, session day, boards)

Phase 282, D-15, D-19 and D-20 (migration B of two): Threat Check becomes the third Train mode.

train_settings:
- ``threat_check_per_session`` SMALLINT NOT NULL, server default 3 (D-02: 3 sequences for everyone,
  existing users included). A constant default is a metadata-only ADD COLUMN. CHECK 0..18; the
  steps of 3 are enforced in the request schema, not here (D-20).
- ``ck_train_settings_some_mode_on`` becomes a three-way OR (never all modes at 0).
- ``threat_check_notice_from`` TIMESTAMPTZ NULL, stamped now() for existing non-guest rows: the
  launch notice (D-19). Guests and rows created later keep NULL.
- ``threat_check_streak_from`` DATE NULL, the row's local launch day: days before it are judged
  without Threat Check, so pre-launch days stay as judged. NULL (rows created later) = the rule
  always applies.

threat_check_sessions:
- ``session_date`` / ``expires_on`` DATE NULL: the trainer's local day the session was opened on
  and the first local day it is no longer current, the window model of ``blunder_check_sessions``.
  A prepared session has neither (it has no day until it is opened); every other status has both
  (``ck_threat_check_sessions_day``). Existing open and completed rows (the beta) are backfilled
  from ``started_at`` in the trainer's stored timezone, next day for the expiry, so an open beta
  session is closed by the first Start after the deploy.
- status CHECK widened to include 'expired'. Index ``ix_threat_check_sessions_user_date``.

threat_check_session_windows:
- Partial index ``ix_threat_check_session_windows_ended_at`` (feeds the weekly board aggregate,
  mirrors ``ix_blunder_check_windows_ended_at``).

train_weekly_standings:
- The board CHECK gains ``threat_check_points`` and ``threat_check_score``. Additive: every
  existing row holds one of the four old keys.

A stored zone Postgres does not know (the app validates names with zoneinfo, whose database can be
newer than the server's) is mapped to 'UTC' via ``pg_timezone_names``, as in the phase 251
migration, so an exotic stored zone can never abort this one.

Downgrade is not data-preserving where the narrower CHECKs cannot hold a row: Threat Check medal
rows are deleted, a Threat-Check-only user (both other sizes at 0) goes back to 6 puzzles, and an
expired Threat Check session goes back to 'completed' (the only closed status the old CHECK
allows). The migration round-trip suites share one database with the router tests in serial CI, so
a row written by an earlier test would otherwise abort the downgrade.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: e4a6c8d0f2b3
Revises: c2e4a6b8d0f1
Create Date: 2026-12-12 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e4a6c8d0f2b3"
down_revision: Union[str, None] = "c2e4a6b8d0f1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LOCAL_ZONE = (
    "COALESCE((SELECT z.name FROM pg_timezone_names AS z WHERE z.name = ts.timezone), 'UTC')"
)

UPGRADE_STATEMENTS: tuple[str, ...] = (
    # --- train_settings ---
    "ALTER TABLE train_settings ADD COLUMN threat_check_per_session SMALLINT NOT NULL DEFAULT 3",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_threat_check "
    "CHECK (threat_check_per_session BETWEEN 0 AND 18)",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_some_mode_on",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_some_mode_on "
    "CHECK (puzzles_per_session > 0 OR blunder_check_per_session > 0 "
    "OR threat_check_per_session > 0)",
    "ALTER TABLE train_settings ADD COLUMN threat_check_notice_from TIMESTAMP WITH TIME ZONE",
    "ALTER TABLE train_settings ADD COLUMN threat_check_streak_from DATE",
    # The notice is for existing real users only; guests and later rows keep NULL.
    """
    UPDATE train_settings AS ts
    SET threat_check_notice_from = now()
    FROM users AS u
    WHERE u.id = ts.user_id AND u.is_guest IS NOT TRUE
    """,
    # The local launch day per row.
    f"""
    UPDATE train_settings AS ts
    SET threat_check_streak_from = (now() AT TIME ZONE {_LOCAL_ZONE})::date
    """,
    # --- threat_check_sessions ---
    "ALTER TABLE threat_check_sessions ADD COLUMN session_date DATE",
    "ALTER TABLE threat_check_sessions ADD COLUMN expires_on DATE",
    f"""
    UPDATE threat_check_sessions AS s
    SET session_date = (
        COALESCE(s.started_at, s.created_at) AT TIME ZONE COALESCE(
            (
                SELECT {_LOCAL_ZONE}
                FROM train_settings AS ts
                WHERE ts.user_id = s.user_id
            ),
            'UTC'
        )
    )::date
    WHERE s.status <> 'prepared'
    """,
    "UPDATE threat_check_sessions SET expires_on = session_date + 1 "
    "WHERE session_date IS NOT NULL",
    "ALTER TABLE threat_check_sessions DROP CONSTRAINT ck_threat_check_sessions_status",
    "ALTER TABLE threat_check_sessions ADD CONSTRAINT ck_threat_check_sessions_status "
    "CHECK (status IN ('prepared', 'open', 'completed', 'expired'))",
    "ALTER TABLE threat_check_sessions ADD CONSTRAINT ck_threat_check_sessions_day "
    "CHECK ((session_date IS NULL) = (expires_on IS NULL) "
    "AND (status = 'prepared') = (session_date IS NULL))",
    "CREATE INDEX ix_threat_check_sessions_user_date "
    "ON threat_check_sessions (user_id, session_date)",
    # --- threat_check_session_windows ---
    "CREATE INDEX ix_threat_check_session_windows_ended_at "
    "ON threat_check_session_windows (ended_at) WHERE ended_at IS NOT NULL",
    # --- train_weekly_standings ---
    "ALTER TABLE train_weekly_standings DROP CONSTRAINT ck_train_weekly_standings_board",
    "ALTER TABLE train_weekly_standings ADD CONSTRAINT ck_train_weekly_standings_board "
    "CHECK (board IN ('points', 'accuracy', 'blunder_check_points', 'blunder_check_score', "
    "'threat_check_points', 'threat_check_score'))",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DELETE FROM train_weekly_standings "
    "WHERE board IN ('threat_check_points', 'threat_check_score')",
    "ALTER TABLE train_weekly_standings DROP CONSTRAINT ck_train_weekly_standings_board",
    "ALTER TABLE train_weekly_standings ADD CONSTRAINT ck_train_weekly_standings_board "
    "CHECK (board IN ('points', 'accuracy', 'blunder_check_points', 'blunder_check_score'))",
    "DROP INDEX ix_threat_check_session_windows_ended_at",
    "DROP INDEX ix_threat_check_sessions_user_date",
    "ALTER TABLE threat_check_sessions DROP CONSTRAINT ck_threat_check_sessions_day",
    "UPDATE threat_check_sessions SET status = 'completed' WHERE status = 'expired'",
    "ALTER TABLE threat_check_sessions DROP CONSTRAINT ck_threat_check_sessions_status",
    "ALTER TABLE threat_check_sessions ADD CONSTRAINT ck_threat_check_sessions_status "
    "CHECK (status IN ('prepared', 'open', 'completed'))",
    "ALTER TABLE threat_check_sessions DROP COLUMN expires_on",
    "ALTER TABLE threat_check_sessions DROP COLUMN session_date",
    "ALTER TABLE train_settings DROP COLUMN threat_check_streak_from",
    "ALTER TABLE train_settings DROP COLUMN threat_check_notice_from",
    "UPDATE train_settings SET puzzles_per_session = 6 "
    "WHERE puzzles_per_session = 0 AND blunder_check_per_session = 0",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_some_mode_on",
    "ALTER TABLE train_settings ADD CONSTRAINT ck_train_settings_some_mode_on "
    "CHECK (puzzles_per_session > 0 OR blunder_check_per_session > 0)",
    "ALTER TABLE train_settings DROP CONSTRAINT ck_train_settings_threat_check",
    "ALTER TABLE train_settings DROP COLUMN threat_check_per_session",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
