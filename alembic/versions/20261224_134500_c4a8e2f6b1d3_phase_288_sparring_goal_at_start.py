"""phase 288: the daily goal a Sparring game was started under

D-51: a game resigned before move 10 gives its slot of the day back once the goal is higher than the one
it was started under.

- ``sparring_games.goal_at_start`` SMALLINT NOT NULL, CHECK 1..3 (a game cannot start with the mode off).
  Existing rows get 3, the highest goal: nothing can be raised above it, so their slots stay used, as
  they were. The default is dropped again, the app always writes the value.

A second migration of the phase, because the first one was already applied to the dev database.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: c4a8e2f6b1d3
Revises: b7d9f1a3c5e8
Create Date: 2026-12-24 13:45:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "c4a8e2f6b1d3"
down_revision: Union[str, None] = "b7d9f1a3c5e8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE sparring_games ADD COLUMN goal_at_start SMALLINT DEFAULT 3 NOT NULL",
    "ALTER TABLE sparring_games ALTER COLUMN goal_at_start DROP DEFAULT",
    "ALTER TABLE sparring_games ADD CONSTRAINT ck_sparring_games_goal_at_start "
    "CHECK (goal_at_start BETWEEN 1 AND 3)",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = ("ALTER TABLE sparring_games DROP COLUMN goal_at_start",)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
