"""threat_check_answers.result: the smaller-threat result

Phase 273, D-70: the drill asks for the biggest threat. An arrow on a smaller one (a capture that
pays on its own square, below the material tier) gets a result of its own, 7, which scores one
point and keeps the window going. The CHECK on `result` learns the value; no row changes.

Downgrade: the old schema has no such result. Those answers become wrong arrows (4), the result
they had before D-70; their points and the window totals stay as they were awarded, so a
downgraded database holds wrong arrows that scored a point in a window that went on. Nothing reads
that combination as an error.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs.

Literal values only: migrations are version-pinned snapshots and must not import live app
constants.

Revision ID: a4c6e8f0b392
Revises: 1d97bdf0d10d
Create Date: 2026-12-11 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a4c6e8f0b392"
down_revision: Union[str, None] = "1d97bdf0d10d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE threat_check_answers DROP CONSTRAINT ck_threat_check_answers_result",
    "ALTER TABLE threat_check_answers ADD CONSTRAINT ck_threat_check_answers_result "
    "CHECK (result IS NULL OR result IN (0, 1, 2, 3, 4, 5, 6, 7))",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "UPDATE threat_check_answers SET result = 4 WHERE result = 7",
    "ALTER TABLE threat_check_answers DROP CONSTRAINT ck_threat_check_answers_result",
    "ALTER TABLE threat_check_answers ADD CONSTRAINT ck_threat_check_answers_result "
    "CHECK (result IS NULL OR result IN (0, 1, 2, 3, 4, 5, 6))",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
