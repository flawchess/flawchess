"""phase 291: belts for Sparring

SEED-261228-b3t. Each of the nine rows of bots has a ladder of nine colours, earned by winning with a
high enough Score %.

- ``sparring_belts``: one row per earned colour (D-01). ``celebrated_at`` is NULL until its modal was
  shown. The game is SET NULL: a belt stays when its game is deleted.
- ``sparring_games.belt_checked_at`` TIMESTAMPTZ NULL: when a win was judged for a belt (D-02). Existing
  wins keep NULL, so they are judged at the player's next visit.

A nullable column without a default and an empty table: metadata-only, short locks on ``sparring_games`` and
``users``.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: e7c1a5d9b3f6
Revises: d5b9f3a7c2e4
Create Date: 2026-12-28 18:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "e7c1a5d9b3f6"
down_revision: Union[str, None] = "d5b9f3a7c2e4"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    "ALTER TABLE sparring_games ADD COLUMN belt_checked_at TIMESTAMP WITH TIME ZONE",
    """
    CREATE TABLE sparring_belts (
        id SERIAL NOT NULL,
        user_id INTEGER NOT NULL,
        rung SMALLINT NOT NULL,
        belt TEXT NOT NULL,
        score SMALLINT NOT NULL,
        sparring_game_id INTEGER,
        earned_at TIMESTAMP WITH TIME ZONE NOT NULL,
        celebrated_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (id),
        CONSTRAINT uq_sparring_belts_user_rung_belt UNIQUE (user_id, rung, belt),
        CONSTRAINT ck_sparring_belts_rung
            CHECK (rung IN (600, 800, 1000, 1200, 1400, 1500, 1600, 1700, 1800)),
        CONSTRAINT ck_sparring_belts_belt
            CHECK (belt IN ('white', 'yellow', 'orange', 'green', 'blue', 'purple', 'red', 'brown', 'black')),
        CONSTRAINT ck_sparring_belts_score CHECK (score BETWEEN 0 AND 100),
        FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE,
        FOREIGN KEY(sparring_game_id) REFERENCES sparring_games (id) ON DELETE SET NULL
    )
    """,
    "CREATE UNIQUE INDEX uq_sparring_belts_game ON sparring_belts (sparring_game_id) "
    "WHERE sparring_game_id IS NOT NULL",
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    "DROP TABLE sparring_belts",
    "ALTER TABLE sparring_games DROP COLUMN belt_checked_at",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
