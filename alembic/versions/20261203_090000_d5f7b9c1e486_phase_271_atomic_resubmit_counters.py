"""phase 271 atomic resubmit counters

Phase 271 (SEED-261202-k8r) made the atomic lease full in every round: only cached
openings are left out, positions resolved in an earlier round are sent again. These three
accumulating per-worker counters measure what that costs, since nothing else records
rounds (tier-3 picks have no lease row, the Caddy log holds about two hours and the
worker endpoints are not traced):

- `atomic_submits`: atomic-lane submits. `submit_count` mixes all four lanes.
- `atomic_resubmits`: atomic-lane submits for a game that already had a stored best move
  and was not complete yet, i.e. a second or later round.
- `plies_resent`: submitted positions that were already resolved before the round. This is
  the direct cost of the full re-lease, to be read against `plies_leased`.

server_default='0' is permanent, as for the hole counters (dbf963851fe0): existing rows
adopt NOT NULL at upgrade, and compare_server_default is off so there is no autogenerate
drift. Passive telemetry only; no column gates anything.

Revision ID: d5f7b9c1e486
Revises: c4e6a8b0d375
Create Date: 2026-12-03 09:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa

from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d5f7b9c1e486"
down_revision: Union[str, Sequence[str], None] = "c4e6a8b0d375"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COUNTER_COLUMNS: tuple[str, ...] = ("atomic_submits", "atomic_resubmits", "plies_resent")


def upgrade() -> None:
    """Upgrade schema."""
    for column in _COUNTER_COLUMNS:
        op.add_column(
            "worker_heartbeats",
            sa.Column(column, sa.BigInteger(), nullable=False, server_default="0"),
        )


def downgrade() -> None:
    """Downgrade schema."""
    for column in reversed(_COUNTER_COLUMNS):
        op.drop_column("worker_heartbeats", column)
