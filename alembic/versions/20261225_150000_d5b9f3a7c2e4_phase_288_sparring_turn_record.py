"""phase 288: what a Sparring turn did not record yet

Owner's UAT (D-67): Sparring is to be improved from what players do in it, and these could not be
read from the stored rows.

- ``sparring_turns.taken_back`` TEXT NOT NULL DEFAULT '': the moves the player had on the board under
  confirmation and did not play, in order, space-separated UCI.
- ``sparring_turns.answer_ms``, ``guess_ms``, ``move_ms`` INTEGER NULL: the time on the player's clock since
  the bot's move appeared, at the threat answer, at the guess and at the confirmed move.
- ``sparring_turns.threat_rules_version`` SMALLINT NULL: the THREAT_RULES_VERSION the turn was graded under.

Existing rows keep '' and NULL (dev only, Sparring is not released). Constant defaults, so every ADD
COLUMN is metadata-only.

A third migration of the phase, because the first two were already applied to the dev database.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: d5b9f3a7c2e4
Revises: c4a8e2f6b1d3
Create Date: 2026-12-25 15:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5b9f3a7c2e4"
down_revision: Union[str, None] = "c4a8e2f6b1d3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE sparring_turns "
    "ADD COLUMN taken_back TEXT DEFAULT '' NOT NULL, "
    "ADD COLUMN answer_ms INTEGER, "
    "ADD COLUMN guess_ms INTEGER, "
    "ADD COLUMN move_ms INTEGER, "
    "ADD COLUMN threat_rules_version SMALLINT",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE sparring_turns "
    "DROP COLUMN taken_back, "
    "DROP COLUMN answer_ms, "
    "DROP COLUMN guess_ms, "
    "DROP COLUMN move_ms, "
    "DROP COLUMN threat_rules_version",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
