"""phase 282 threat check: rules version and reports

Phase 282, D-11 and D-13 (migration A of three; built first so both are in use during the UAT).

threat_check_windows:
- ``rules_version`` SMALLINT NOT NULL, server default 1. A constant default is a metadata-only ADD
  COLUMN, so every existing window reads 1 (the D-73 rules it was graded under) instantly. The app
  writes its current ``THREAT_RULES_VERSION`` on every insert; reads serve only that version.

threat_check_reports (new): a trainer's disagreement with the key of one served question. One row
per user, served window and question (a second report replaces the first). ``reason`` is TEXT +
CHECK (no native enum), ``comment`` at most 500 characters, ``rules_version`` is the version of the
key the report was made against. Both foreign keys cascade: the comment is the user's own text.

Downgrade drops the table and the column. Reports are lost; windows lose nothing the old code
reads.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: c2e4a6b8d0f1
Revises: b7d3f1a9c5e2
Create Date: 2026-12-11 18:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c2e4a6b8d0f1"
down_revision: Union[str, None] = "b7d3f1a9c5e2"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE threat_check_windows ADD COLUMN rules_version SMALLINT NOT NULL DEFAULT 1",
    """
    CREATE TABLE threat_check_reports (
        id BIGSERIAL NOT NULL,
        user_id INTEGER NOT NULL,
        session_window_id BIGINT NOT NULL,
        question_idx SMALLINT NOT NULL,
        reason TEXT NOT NULL,
        comment TEXT,
        rules_version SMALLINT NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        CONSTRAINT uq_threat_check_reports_user_question
            UNIQUE (user_id, session_window_id, question_idx),
        CONSTRAINT ck_threat_check_reports_idx CHECK (question_idx BETWEEN 1 AND 6),
        CONSTRAINT ck_threat_check_reports_reason
            CHECK (reason IN ('not_a_threat', 'threat_missed', 'answer_should_count')),
        CONSTRAINT ck_threat_check_reports_comment
            CHECK (comment IS NULL OR char_length(comment) <= 500),
        FOREIGN KEY (user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY (session_window_id)
            REFERENCES threat_check_session_windows (id) ON DELETE CASCADE
    )
    """,
    "CREATE INDEX ix_threat_check_reports_session_window "
    "ON threat_check_reports (session_window_id)",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE threat_check_reports",
    "ALTER TABLE threat_check_windows DROP COLUMN rules_version",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
