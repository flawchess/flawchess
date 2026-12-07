"""users bot_games_in_lists, bot_games_in_statistics

Revision ID: e8b2c6f4a913
Revises: d5f7b9c1e486
Create Date: 2026-12-07 12:00:00+00:00

Phase 278 (SEED-261207-b7g): the Opponent filter is replaced by two persistent
settings. Bot games show in the Library lists by default and stay out of
statistics by default. Adding a NOT NULL column with a constant default is a
metadata-only change in PostgreSQL 11+, so the users table is not rewritten.
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "e8b2c6f4a913"
down_revision: Union[str, Sequence[str], None] = "d5f7b9c1e486"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.add_column(
        "users",
        sa.Column(
            "bot_games_in_lists", sa.Boolean(), server_default=sa.text("true"), nullable=False
        ),
    )
    op.add_column(
        "users",
        sa.Column(
            "bot_games_in_statistics",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
    )


def downgrade() -> None:
    """Downgrade schema."""
    op.drop_column("users", "bot_games_in_statistics")
    op.drop_column("users", "bot_games_in_lists")
