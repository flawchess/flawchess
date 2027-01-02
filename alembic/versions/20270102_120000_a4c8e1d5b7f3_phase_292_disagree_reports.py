"""phase 292: the Threat Check reports become disagree_reports, shared with Sparring

`threat_check_reports` is renamed with everything named after it, and keeps its rows and ids. New:
- ``sparring_turn_id`` (FK, cascade), one report per turn. A row has exactly one source: a Threat Check
  question (window and index) or a Sparring turn.
- ``question_idx``, ``session_window_id`` and ``rules_version`` are nullable, for Sparring. A check keeps
  the rules version of a Threat Check report mandatory.
- Three more reasons. "other" needs a comment.

The table is tiny (22 rows on prod on 2027-01-02), so the locks are short.

Downgrade deletes what the old table cannot hold: the Sparring reports and those with the reason "other".

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import live app
constants.

Revision ID: a4c8e1d5b7f3
Revises: f2d8b6c4a1e9
Create Date: 2027-01-02 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4c8e1d5b7f3"
down_revision: Union[str, None] = "f2d8b6c4a1e9"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_OLD, _NEW = "threat_check_reports", "disagree_reports"
# What follows the table's name in the names of its constraints.
_CONSTRAINTS = (
    ("", "_pkey"),
    ("", "_user_id_fkey"),
    ("", "_session_window_id_fkey"),
    ("uq_", "_user_question"),
    ("ck_", "_idx"),
    ("ck_", "_reason"),
    ("ck_", "_comment"),
)


def _rename(old: str, new: str) -> tuple[str, ...]:
    return (
        f"ALTER TABLE {old} RENAME TO {new}",
        f"ALTER SEQUENCE {old}_id_seq RENAME TO {new}_id_seq",
        f"ALTER INDEX ix_{old}_session_window RENAME TO ix_{new}_session_window",
        *(
            f"ALTER TABLE {new} RENAME CONSTRAINT {prefix}{old}{suffix} TO {prefix}{new}{suffix}"
            for prefix, suffix in _CONSTRAINTS
        ),
    )


UPGRADE_STATEMENTS: tuple[str, ...] = (
    *_rename(_OLD, _NEW),
    """
    ALTER TABLE disagree_reports
        ALTER COLUMN session_window_id DROP NOT NULL,
        ALTER COLUMN question_idx DROP NOT NULL,
        ALTER COLUMN rules_version DROP NOT NULL,
        ADD COLUMN sparring_turn_id BIGINT REFERENCES sparring_turns (id) ON DELETE CASCADE,
        ADD CONSTRAINT uq_disagree_reports_sparring_turn UNIQUE (sparring_turn_id),
        DROP CONSTRAINT ck_disagree_reports_reason,
        ADD CONSTRAINT ck_disagree_reports_reason CHECK (reason IN ('not_a_threat', 'threat_missed',
            'answer_should_count', 'critical_guess_wrong', 'move_good_enough', 'other')),
        ADD CONSTRAINT ck_disagree_reports_source CHECK (
            num_nonnulls(session_window_id, sparring_turn_id) = 1
            AND (session_window_id IS NULL) = (question_idx IS NULL)),
        ADD CONSTRAINT ck_disagree_reports_other_comment
            CHECK (reason <> 'other' OR comment IS NOT NULL),
        ADD CONSTRAINT ck_disagree_reports_rules_version
            CHECK (session_window_id IS NULL OR rules_version IS NOT NULL)
    """,
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DELETE FROM disagree_reports WHERE sparring_turn_id IS NOT NULL OR reason = 'other'",
    """
    ALTER TABLE disagree_reports
        DROP CONSTRAINT ck_disagree_reports_rules_version,
        DROP CONSTRAINT ck_disagree_reports_other_comment,
        DROP CONSTRAINT ck_disagree_reports_source,
        DROP CONSTRAINT ck_disagree_reports_reason,
        ADD CONSTRAINT ck_disagree_reports_reason
            CHECK (reason IN ('not_a_threat', 'threat_missed', 'answer_should_count')),
        DROP COLUMN sparring_turn_id,
        ALTER COLUMN session_window_id SET NOT NULL,
        ALTER COLUMN question_idx SET NOT NULL,
        ALTER COLUMN rules_version SET NOT NULL
    """,
    *_rename(_NEW, _OLD),
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
