"""phase 285: Maia's policy per threat question, versioned anchor rejections

threat_check_questions:
- ``maia_policy`` JSONB NULL: Maia's policy of the null-move position and the Elo it was read at
  (``{"elo": ..., "probs": {uci: p}}``). Phase 285 asks a threat question only when Maia gives its
  key at least 15%; the policy is kept so that a later rule round reads it instead of asking Maia
  again. NULL for the other verdicts and on every row from before: the first regrade of such a
  window asks Maia (`scripts/threat_check/regrade_windows.py`) and stores the answer.

threat_check_anchor_rejections:
- ``rules_version`` SMALLINT NULL: set when only the question exclusions of that rules version
  turned the anchor down; such a row counts as a rejection only while that version is current.
  NULL (every row from before) is a rejection by the grader's verdict, permanent as before.

Both columns are nullable without a default: no table rewrite.

Revision ID: e8b0c2d4f6a1
Revises: c4e6a8b0d2f3
Create Date: 2026-12-21 20:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision: str = "e8b0c2d4f6a1"
down_revision: Union[str, None] = "c4e6a8b0d2f3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# A row with a rules version is an exclusion, not a rejection by verdict. Without the column the
# older code would read it as rejected for good, so those rows go with it (review, Phase 285).
DELETE_EXCLUSIONS = "DELETE FROM threat_check_anchor_rejections WHERE rules_version IS NOT NULL"


def upgrade() -> None:
    op.add_column(
        "threat_check_questions", sa.Column("maia_policy", postgresql.JSONB(), nullable=True)
    )
    op.add_column(
        "threat_check_anchor_rejections",
        sa.Column("rules_version", sa.SmallInteger(), nullable=True),
    )


def downgrade() -> None:
    op.execute(DELETE_EXCLUSIONS)
    op.drop_column("threat_check_anchor_rejections", "rules_version")
    op.drop_column("threat_check_questions", "maia_policy")
