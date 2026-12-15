"""game_flaws: vacuum at 5% dead or inserted rows instead of 20%

With the default scale factor the 8.7M-row table waits for about 1.7M dead rows. Between two
vacuums the visibility map goes stale and the index-only scans on ix_game_flaws_facepalm_inputs
fetch the wide heap rows again (57% of pages all-visible on prod, 2026-12-15). game_positions
already runs on these values.

Storage parameters only: no row changes and no table rewrite. On prod the first autovacuum starts
soon after the deploy, because the table is already past the new threshold.

Revision ID: b7d3f1a9c5e2
Revises: a4c6e8f0b392
Create Date: 2026-12-15 15:00:00
"""

from typing import Sequence, Union

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b7d3f1a9c5e2"
down_revision: Union[str, None] = "a4c6e8f0b392"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute(
        "ALTER TABLE game_flaws SET ("
        "autovacuum_vacuum_scale_factor = 0.05, "
        "autovacuum_vacuum_insert_scale_factor = 0.05)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE game_flaws RESET ("
        "autovacuum_vacuum_scale_factor, autovacuum_vacuum_insert_scale_factor)"
    )
