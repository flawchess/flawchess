"""threat check: the engine answers behind a question's key

threat_check_questions:
- ``evidence`` JSONB NULL: the searches the grading of the question consumed (position, MultiPV
  count, node budget, lines). With them a rule round grades the stored window again without the
  engine, instead of deleting it and building another (SEED-261220-e4v). NULL on every row from
  before: such a question is searched again by its first regrade
  (`scripts/threat_check/regrade_windows.py`), which stores the answers.

Revision ID: c4e6a8b0d2f3
Revises: a7c9e1f3b5d8
Create Date: 2026-12-20 16:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "c4e6a8b0d2f3"
down_revision: Union[str, None] = "a7c9e1f3b5d8"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "threat_check_questions", sa.Column("evidence", postgresql.JSONB(), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("threat_check_questions", "evidence")
