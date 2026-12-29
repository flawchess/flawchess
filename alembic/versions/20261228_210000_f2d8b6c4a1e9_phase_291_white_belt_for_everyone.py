"""phase 291: the white belt is for everyone

D-12. A player starts with the white belt, so it is not earned and not stored: ``belt`` no longer allows
it. The first belt to earn is yellow, at 60%.

A win that had earned white counts as not judged yet, so the player's next visit measures it against yellow.
Only databases that ran Phase 291 before its release have such wins; on prod the table is empty.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: f2d8b6c4a1e9
Revises: e7c1a5d9b3f6
Create Date: 2026-12-28 21:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f2d8b6c4a1e9"
down_revision: Union[str, None] = "e7c1a5d9b3f6"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "UPDATE sparring_games SET belt_checked_at = NULL "
    "WHERE id IN (SELECT sparring_game_id FROM sparring_belts WHERE belt = 'white')",
    "DELETE FROM sparring_belts WHERE belt = 'white'",
    "ALTER TABLE sparring_belts DROP CONSTRAINT ck_sparring_belts_belt",
    "ALTER TABLE sparring_belts ADD CONSTRAINT ck_sparring_belts_belt "
    "CHECK (belt IN ('yellow', 'orange', 'green', 'blue', 'purple', 'red', 'brown', 'black'))",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE sparring_belts DROP CONSTRAINT ck_sparring_belts_belt",
    "ALTER TABLE sparring_belts ADD CONSTRAINT ck_sparring_belts_belt "
    "CHECK (belt IN ('white', 'yellow', 'orange', 'green', 'blue', 'purple', 'red', 'brown', 'black'))",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
