"""blunder_check_windows attempt, repeat arm

Phase 280 (SEED-261208-q7m): a missed Blunder Check blunder is served again, up to three times
in all. `attempt` says which serve a window is (1 = first serve, the value of every existing
row). A repeat is stored under its own arm value (2), so the score calibration that reads the
main and exploration arms never mixes repeats in. A repeat always carries the repeat arm and a
first serve never does.

Adding a NOT NULL column with a constant default is a metadata-only change in PostgreSQL 11+.
The CHECK constraints are validated with one scan of a table of a few thousand rows.

Downgrade: the old schema has no repeat arm. Repeat windows are kept and moved to the main arm
(0): deleting them would leave completed sessions with missing positions and change the points
boards. The score calibration then reads them as main-arm windows, which the old code cannot
tell apart anyway. The downgrade loses the attempt numbers. An upgrade after it reads every
former repeat as a first serve on the main arm, so a former repeat that was missed starts a
chain of its own with two more chances, and the calibration counts former repeats. After a
downgrade on a database that holds repeats, delete or re-number those rows by hand before
upgrading again.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs.

Literal values only: migrations are version-pinned snapshots and must not import live app
constants.

Revision ID: f1a3c5e7b280
Revises: e8b2c6f4a913
Create Date: 2026-12-08 12:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f1a3c5e7b280"
down_revision: Union[str, None] = "e8b2c6f4a913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE blunder_check_windows ADD COLUMN attempt SMALLINT NOT NULL DEFAULT 1",
    "ALTER TABLE blunder_check_windows DROP CONSTRAINT ck_blunder_check_windows_selection_arm",
    "ALTER TABLE blunder_check_windows ADD CONSTRAINT ck_blunder_check_windows_selection_arm "
    "CHECK (selection_arm IS NULL OR selection_arm IN (0, 1, 2))",
    "ALTER TABLE blunder_check_windows ADD CONSTRAINT ck_blunder_check_windows_attempt "
    "CHECK (attempt BETWEEN 1 AND 3)",
    "ALTER TABLE blunder_check_windows ADD CONSTRAINT ck_blunder_check_windows_attempt_arm "
    "CHECK ((attempt > 1) = (COALESCE(selection_arm, 0) = 2))",
)

# The two attempt constraints go first: moving a repeat to arm 0 would violate the attempt/arm one.
DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE blunder_check_windows DROP CONSTRAINT ck_blunder_check_windows_attempt_arm",
    "ALTER TABLE blunder_check_windows DROP CONSTRAINT ck_blunder_check_windows_attempt",
    "UPDATE blunder_check_windows SET selection_arm = 0 WHERE selection_arm = 2",
    "ALTER TABLE blunder_check_windows DROP CONSTRAINT ck_blunder_check_windows_selection_arm",
    "ALTER TABLE blunder_check_windows ADD CONSTRAINT ck_blunder_check_windows_selection_arm "
    "CHECK (selection_arm IS NULL OR selection_arm IN (0, 1))",
    "ALTER TABLE blunder_check_windows DROP COLUMN attempt",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
