"""Phase 290: pack game_flaws.allowed_pv_lines / missed_pv_lines from JSONB into smallint[].

Format (`app/core/pv_lines.py`): three values per node: best, second, second move. Centipawns as
they are, a mate as +/-(20000 + N), a move as from * 512 + to * 8 + promotion, NULL for no value.
SQL NULL stays "not computed yet", `{}` replaces `[]` ("no line").

THIS REWRITES THE WHOLE TABLE UNDER AN EXCLUSIVE LOCK, on purpose (290 CONTEXT D-05). On prod
(9.3 M rows, 18 GB) that is about 4 to 6 minutes, and it runs in the container entrypoint, so the
API is down that long. Deploy at a quiet hour, outside 00:00 to 02:30 UTC (nightly dump, package
updates, possible reboot). Needs about 3.5 GB of free disk plus WAL; the old table is freed at commit.

Before the release `scripts/check_pv_line_packing.py` runs the two functions below over every line of the
target database. Here only the row, NULL, empty and node counts are compared, because a full
comparison would triple the downtime.

Everything runs in one transaction: a failure leaves the old table and the old Alembic head. The
backend container restarts by itself and would try again, so stop it first after a failure (a
lock timeout is the one failure where trying again is right).

Also drops ix_game_flaws_blob_backfill (partial, WHERE allowed_pv_lines IS NULL). The tier-4 lottery
that scanned it moved to games.blobs_completed_at in SEED-125 (2026-07-28), and no query has used
it since.

Afterwards run `VACUUM (ANALYZE) game_flaws` by hand: the new table has no visibility map, which
the index-only scans of ix_game_flaws_facepalm_inputs need.

Literal values only: migrations are version-pinned snapshots and must not import live app code.

Revision ID: d3a7c5e9f1b2
Revises: b82ccfd602d7
Create Date: 2026-12-27 23:00:00

"""

from typing import Any, NamedTuple, Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "d3a7c5e9f1b2"
down_revision: Union[str, None] = "b82ccfd602d7"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

LOCK_TIMEOUT: str = "60s"
# How often the server looks whether the client is still there. By default it never does during a
# running statement: a stopped backend container would leave the rewrite running, and its exclusive
# lock would block every later start until it is done.
CLIENT_CHECK_INTERVAL: str = "5s"

# Raises on everything the format cannot hold: a value that is not an array, a node with both a
# centipawn and a mate score, |cp| >= 20000 (would read back as a mate), a mate beyond the smallint
# range, a fraction, a second move that is not UCI. It does NOT notice extra or missing keys: checking
# every node for them costs a third more downtime, and scripts/check_pv_line_packing.py compares
# every line beforehand. That run is mandatory before each conversion.
PACK_FUNCTION_SQL: str = """
CREATE OR REPLACE FUNCTION phase_290_pack_pv_lines(j jsonb) RETURNS smallint[]
LANGUAGE plpgsql IMMUTABLE STRICT PARALLEL SAFE AS $$
DECLARE
  n jsonb; r smallint[] := '{}'; su text; cp int; mate int; i int := 0;
  len int := jsonb_array_length(j);
BEGIN
  IF len = 0 THEN RETURN r; END IF;
  r := array_fill(NULL::smallint, ARRAY[len * 3]);
  FOR k IN 0 .. len - 1 LOOP
    n := j -> k;
    cp := n ->> 'b'; mate := n ->> 'bm';
    IF abs(cp) >= 20000 OR abs(mate) > 12767 OR (cp IS NOT NULL AND mate IS NOT NULL) THEN
      RAISE EXCEPTION 'pv line best score does not fit the packed format';
    END IF;
    IF cp IS NOT NULL THEN r[i + 1] := cp;
    ELSIF mate IS NOT NULL THEN r[i + 1] := mate + CASE WHEN mate < 0 THEN -20000 ELSE 20000 END;
    END IF;
    cp := n ->> 's'; mate := n ->> 'sm';
    IF abs(cp) >= 20000 OR abs(mate) > 12767 OR (cp IS NOT NULL AND mate IS NOT NULL) THEN
      RAISE EXCEPTION 'pv line second score does not fit the packed format';
    END IF;
    IF cp IS NOT NULL THEN r[i + 2] := cp;
    ELSIF mate IS NOT NULL THEN r[i + 2] := mate + CASE WHEN mate < 0 THEN -20000 ELSE 20000 END;
    END IF;
    su := n ->> 'su';
    IF su <> '' THEN
      IF su !~ '^[a-h][1-8][a-h][1-8][nbrq]?$' THEN
        RAISE EXCEPTION 'pv line second move is not a UCI move';
      END IF;
      r[i + 3] := (ascii(su) - 97 + 8 * (ascii(substr(su, 2, 1)) - 49)) * 512
                + (ascii(substr(su, 3, 1)) - 97 + 8 * (ascii(substr(su, 4, 1)) - 49)) * 8
                + CASE WHEN length(su) = 5 THEN strpos('-nbrq', substr(su, 5, 1)) ELSE 0 END;
    END IF;
    i := i + 3;
  END LOOP;
  RETURN r;
END $$
"""

UNPACK_FUNCTION_SQL: str = """
CREATE OR REPLACE FUNCTION phase_290_unpack_pv_lines(a smallint[]) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE STRICT PARALLEL SAFE AS $$
DECLARE
  o text := ''; v int; m int; f int; t int; i int := 1; len int := cardinality(a);
BEGIN
  IF len = 0 THEN RETURN '[]'::jsonb; END IF;
  IF len % 3 <> 0 THEN RAISE EXCEPTION 'packed pv line has an incomplete node'; END IF;
  WHILE i < len LOOP
    IF i > 1 THEN o := o || ','; END IF;
    v := a[i];
    IF v IS NULL THEN o := o || '{"b":null,"bm":null,';
    ELSIF v >= 20000 THEN o := o || '{"b":null,"bm":' || (v - 20000) || ',';
    ELSIF v <= -20000 THEN o := o || '{"b":null,"bm":' || (v + 20000) || ',';
    ELSE o := o || '{"b":' || v || ',"bm":null,'; END IF;
    v := a[i + 1];
    IF v IS NULL THEN o := o || '"s":null,"sm":null,"su":"';
    ELSIF v >= 20000 THEN o := o || '"s":null,"sm":' || (v - 20000) || ',"su":"';
    ELSIF v <= -20000 THEN o := o || '"s":null,"sm":' || (v + 20000) || ',"su":"';
    ELSE o := o || '"s":' || v || ',"sm":null,"su":"'; END IF;
    m := a[i + 2];
    IF m IS NOT NULL THEN
      f := m >> 9; t := (m >> 3) & 63;
      o := o || chr(97 + (f & 7)) || chr(49 + (f >> 3)) || chr(97 + (t & 7)) || chr(49 + (t >> 3))
             || CASE WHEN m & 7 = 0 THEN '' ELSE substr('-nbrq', m & 7, 1) END;
    END IF;
    o := o || '"}';
    i := i + 3;
  END LOOP;
  RETURN ('[' || o || ']')::jsonb;
END $$
"""

DROP_FUNCTIONS_SQL: tuple[str, ...] = (
    "DROP FUNCTION IF EXISTS phase_290_pack_pv_lines(jsonb)",
    "DROP FUNCTION IF EXISTS phase_290_unpack_pv_lines(smallint[])",
)

ALTER_TO_PACKED_SQL: str = (
    "ALTER TABLE game_flaws"
    " ALTER COLUMN allowed_pv_lines TYPE smallint[] USING phase_290_pack_pv_lines(allowed_pv_lines),"
    " ALTER COLUMN missed_pv_lines TYPE smallint[] USING phase_290_pack_pv_lines(missed_pv_lines)"
)
ALTER_TO_JSONB_SQL: str = (
    "ALTER TABLE game_flaws"
    " ALTER COLUMN allowed_pv_lines TYPE jsonb USING phase_290_unpack_pv_lines(allowed_pv_lines),"
    " ALTER COLUMN missed_pv_lines TYPE jsonb USING phase_290_unpack_pv_lines(missed_pv_lines)"
)

_COUNTS_TEMPLATE: str = (
    "SELECT count(*), count(allowed_pv_lines), count(missed_pv_lines),"
    " count(*) FILTER (WHERE {a} = 0), count(*) FILTER (WHERE {m} = 0),"
    " coalesce(sum({a}), 0), coalesce(sum({m}), 0) FROM game_flaws"
)
JSONB_COUNTS_SQL: str = _COUNTS_TEMPLATE.format(
    a="jsonb_array_length(allowed_pv_lines)", m="jsonb_array_length(missed_pv_lines)"
)
PACKED_COUNTS_SQL: str = _COUNTS_TEMPLATE.format(
    a="(cardinality(allowed_pv_lines) / 3)", m="(cardinality(missed_pv_lines) / 3)"
)


class LineCounts(NamedTuple):
    """What the conversion must not change."""

    rows: int
    allowed_set: int
    missed_set: int
    allowed_empty: int
    missed_empty: int
    allowed_nodes: int
    missed_nodes: int


def _counts(sql: str) -> LineCounts:
    row: Any = op.get_bind().execute(sa.text(sql)).one()
    return LineCounts(*(int(value) for value in row))


def _lock_table() -> None:
    op.execute(f"SET LOCAL lock_timeout = '{LOCK_TIMEOUT}'")
    op.execute(f"SET LOCAL client_connection_check_interval = '{CLIENT_CHECK_INTERVAL}'")
    op.execute("LOCK TABLE game_flaws IN ACCESS EXCLUSIVE MODE")


def _convert(counts_before_sql: str, alter_sql: str, counts_after_sql: str) -> None:
    """Rewrite both columns and compare the counts. The caller holds the exclusive lock."""
    # Driver-level: sa.text() would read the `:null` inside the function bodies as a bind param.
    op.get_bind().exec_driver_sql(PACK_FUNCTION_SQL)
    op.get_bind().exec_driver_sql(UNPACK_FUNCTION_SQL)
    before = _counts(counts_before_sql)
    op.execute(alter_sql)
    after = _counts(counts_after_sql)
    if before != after:
        raise RuntimeError(f"pv line conversion changed the counts: {before} to {after}")
    for drop_sql in DROP_FUNCTIONS_SQL:
        op.execute(drop_sql)
    op.execute("ANALYZE game_flaws")


def upgrade() -> None:
    _lock_table()
    op.execute("DROP INDEX IF EXISTS ix_game_flaws_blob_backfill")
    _convert(JSONB_COUNTS_SQL, ALTER_TO_PACKED_SQL, PACKED_COUNTS_SQL)


def downgrade() -> None:
    """Convert back to exactly the old JSONB. About 10 minutes under the lock at prod's size."""
    _lock_table()
    _convert(PACKED_COUNTS_SQL, ALTER_TO_JSONB_SQL, JSONB_COUNTS_SQL)
    op.create_index(
        "ix_game_flaws_blob_backfill",
        "game_flaws",
        ["game_id"],
        unique=False,
        postgresql_where=sa.text("allowed_pv_lines IS NULL"),
    )
