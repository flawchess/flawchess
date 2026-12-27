"""Replace ix_gp_user_endgame_game by a version without INCLUDE, drop ix_gp_full_hash_opening.

SEED-261210-w8n and SEED-261227-p6d, both on game_positions:

1. ix_gp_user_endgame_span: same key and predicate as ix_gp_user_endgame_game, without
   INCLUDE (eval_cp, eval_mate). Since Phase 281 every reader takes the entry eval from the row
   before the span by a primary-key probe, so nothing reads the two columns from the index. The
   old index is dropped only after the new one is valid.
2. ix_gp_full_hash_opening: dropped. It served the cross-user dedup lookup before
   opening_position_eval took over; its last scan on prod was on 2026-09-11.

THE OPERATOR BUILDS THE NEW INDEX ON PROD BEFORE THE RELEASE. `alembic upgrade head` runs in the
container entrypoint before the app starts, so building about 29 million entries here would be
downtime. In psql, outside a transaction:

    CREATE INDEX CONCURRENTLY IF NOT EXISTS ix_gp_user_endgame_span
        ON game_positions (user_id, game_id, endgame_class, ply)
        WHERE endgame_class IS NOT NULL;
    SELECT indisvalid, pg_get_indexdef(indexrelid) FROM pg_index
        WHERE indexrelid = 'ix_gp_user_endgame_span'::regclass;

It must say `t` and show the definition above before the deploy. The new name lets both indexes
exist side by side meanwhile.

THE TWO DROPS CAN BLOCK. DROP INDEX CONCURRENTLY waits for every transaction that holds a lock on
game_positions (the nightly pg_dump, a repair script, an open psql transaction, a REINDEX), and prod
has no lock timeout, so the site would stay down until that transaction ends. Before the deploy
either run both drops by hand as well (the upgrade is then a no-op), or make sure that
pg_stat_activity shows no long transaction and stay away from the dump window (from 00:15 UTC).

IF NOT EXISTS checks the name only and would accept an INVALID leftover of a failed concurrent
build. _build_index therefore checks the result, and drops and rebuilds an invalid index. It
creates first and checks second: CREATE waits for a build that is still running in another
session, which would look invalid until it is done.

Literal values only: migrations are version-pinned snapshots and must not import live app
constants.

Revision ID: b82ccfd602d7
Revises: e8b0c2d4f6a1
Create Date: 2026-12-27 21:30:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "b82ccfd602d7"
down_revision: Union[str, None] = "e8b0c2d4f6a1"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

NEW_INDEX: str = "ix_gp_user_endgame_span"
OLD_ENDGAME_INDEX: str = "ix_gp_user_endgame_game"
OLD_OPENING_INDEX: str = "ix_gp_full_hash_opening"

CREATE_NEW_SQL: str = (
    f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {NEW_INDEX} "
    "ON game_positions (user_id, game_id, endgame_class, ply) "
    "WHERE endgame_class IS NOT NULL"
)
CREATE_OLD_ENDGAME_SQL: str = (
    f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {OLD_ENDGAME_INDEX} "
    "ON game_positions (user_id, game_id, endgame_class, ply) "
    "INCLUDE (eval_cp, eval_mate) "
    "WHERE endgame_class IS NOT NULL"
)
CREATE_OLD_OPENING_SQL: str = (
    f"CREATE INDEX CONCURRENTLY IF NOT EXISTS {OLD_OPENING_INDEX} "
    "ON game_positions (full_hash) WHERE ply <= 20"
)
_INVALID_INDEX_SQL: str = (
    "SELECT 1 FROM pg_index i JOIN pg_class c ON c.oid = i.indexrelid "
    "WHERE c.relname = :name AND c.relnamespace = 'public'::regnamespace AND NOT i.indisvalid"
)


def _build_index(name: str, create_sql: str) -> None:
    """Create the index unless it exists; drop and rebuild an INVALID leftover of the same name."""
    op.execute(create_sql)
    invalid = op.get_bind().execute(sa.text(_INVALID_INDEX_SQL), {"name": name}).first()
    if invalid is not None:
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {name}")
        op.execute(create_sql)


def upgrade() -> None:
    """Build the slim endgame index (no-op where pre-built), then drop the two old indexes."""
    with op.get_context().autocommit_block():
        _build_index(NEW_INDEX, CREATE_NEW_SQL)
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {OLD_ENDGAME_INDEX}")
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {OLD_OPENING_INDEX}")


def downgrade() -> None:
    """Rebuild both old indexes, then drop the slim one."""
    with op.get_context().autocommit_block():
        _build_index(OLD_ENDGAME_INDEX, CREATE_OLD_ENDGAME_SQL)
        _build_index(OLD_OPENING_INDEX, CREATE_OLD_OPENING_SQL)
        op.execute(f"DROP INDEX CONCURRENTLY IF EXISTS {NEW_INDEX}")
