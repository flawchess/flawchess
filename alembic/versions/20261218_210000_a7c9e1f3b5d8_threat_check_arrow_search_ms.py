"""threat check: how long the search of a drawn arrow took

threat_check_answers:
- ``arrow_search_ms`` INTEGER NULL: the wall time of the engine search behind an arrow outside the
  stored lines, the wait for a pool worker included, in the request that wrote the grade. The drill
  stands still for that long. NULL when the answer needed no search, and on every row from before.

The search shared a FIFO worker queue with the eval drain and froze the board for seconds
(2026-12-18); nothing recorded how long. No backfill: the time is gone.

Revision ID: a7c9e1f3b5d8
Revises: f6b8d0e2a4c7
Create Date: 2026-12-18 21:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "a7c9e1f3b5d8"
down_revision: Union[str, None] = "f6b8d0e2a4c7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("threat_check_answers", sa.Column("arrow_search_ms", sa.Integer(), nullable=True))


def downgrade() -> None:
    op.drop_column("threat_check_answers", "arrow_search_ms")
