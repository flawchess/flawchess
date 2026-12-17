"""phase 282 threat check: the better-move step

Phase 282, D-33 (migration C, after B because dev had already run B).

threat_check_windows:
- ``best_move_uci`` VARCHAR(5) NULL: Stockfish's best move at the last question, where the game's
  blunder happened. A snapshot (as ``blunder_check_windows.key_uci``), so a deleted or re-analysed
  game cannot change or remove the task. Filled from ``game_positions`` for existing windows.
- A best move that IS the game's blunder (1 of 325 dev windows) is stored as NULL: the trainer
  would read "Well played" for the move the solution calls a blunder. The app never prepares such a
  window any more, and serves only windows with a best move.
- Windows without a best move that were never served are deleted, which frees their anchors. A
  prepared session that holds one is deleted first (it is prepared again); a window of a played
  session stays as history, without the step.

threat_check_session_windows:
- ``better_move_uci`` VARCHAR(5), ``better_move_tier`` SMALLINT (0 wrong, 1 inaccuracy, 2 good) and
  ``better_move_at`` TIMESTAMPTZ, as on ``blunder_check_windows``; all or none, and only on a window
  that has ended (``ck_threat_check_session_windows_better_move``).
- ``points_possible`` + 1 for the slots of prepared and open sessions, which are played with the new
  step. Finished sessions keep their points. On prod this touches nothing: migration B deletes the
  beta's sessions in the same deploy (D-32).

Downgrade takes the step's point out of the slots of prepared and open sessions again, on offer and
earned, and drops the columns: a later upgrade adds it back once, and the step is offered again.
Closed sessions keep their points.

UPGRADE_STATEMENTS / DOWNGRADE_STATEMENTS are module-level so the migration test runs exactly what
Alembic runs. Literal values only: migrations are version-pinned snapshots and must not import
live app constants.

Revision ID: f6b8d0e2a4c7
Revises: e4a6c8d0f2b3
Create Date: 2026-12-15 18:00:00
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "f6b8d0e2a4c7"
down_revision: Union[str, None] = "e4a6c8d0f2b3"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

UPGRADE_STATEMENTS: tuple[str, ...] = (
    # --- threat_check_windows ---
    "ALTER TABLE threat_check_windows ADD COLUMN best_move_uci VARCHAR(5)",
    # The last move in move_ucis is the game's blunder.
    """
    UPDATE threat_check_windows AS w
    SET best_move_uci = gp.best_move
    FROM games AS g
    JOIN game_positions AS gp ON gp.user_id = g.user_id AND gp.game_id = g.id
    WHERE g.id = w.game_id
      AND gp.ply = w.anchor_ply
      AND gp.best_move IS NOT NULL
      AND gp.best_move <> split_part(w.move_ucis, ' ', -1)
    """,
    """
    DELETE FROM threat_check_sessions AS s
    USING threat_check_session_windows AS sw
    JOIN threat_check_windows AS w ON w.id = sw.window_id
    WHERE sw.session_id = s.id AND s.status = 'prepared' AND w.best_move_uci IS NULL
    """,
    """
    DELETE FROM threat_check_windows AS w
    WHERE w.best_move_uci IS NULL
      AND NOT EXISTS (
          SELECT 1 FROM threat_check_session_windows AS sw WHERE sw.window_id = w.id
      )
    """,
    # --- threat_check_session_windows ---
    "ALTER TABLE threat_check_session_windows ADD COLUMN better_move_uci VARCHAR(5)",
    "ALTER TABLE threat_check_session_windows ADD COLUMN better_move_tier SMALLINT",
    "ALTER TABLE threat_check_session_windows ADD COLUMN better_move_at TIMESTAMP WITH TIME ZONE",
    "ALTER TABLE threat_check_session_windows "
    "ADD CONSTRAINT ck_threat_check_session_windows_better_move_tier "
    "CHECK (better_move_tier IS NULL OR better_move_tier IN (0, 1, 2))",
    "ALTER TABLE threat_check_session_windows "
    "ADD CONSTRAINT ck_threat_check_session_windows_better_move CHECK ("
    "(better_move_uci IS NULL) = (better_move_tier IS NULL) "
    "AND (better_move_at IS NULL) = (better_move_tier IS NULL) "
    "AND (better_move_tier IS NULL OR outcome IS NOT NULL))",
    """
    UPDATE threat_check_session_windows AS sw
    SET points_possible = sw.points_possible + 1
    FROM threat_check_sessions AS s, threat_check_windows AS w
    WHERE s.id = sw.session_id
      AND w.id = sw.window_id
      AND s.status IN ('prepared', 'open')
      AND w.best_move_uci IS NOT NULL
    """,
)

DOWNGRADE_STATEMENTS: tuple[str, ...] = (
    # Review fix (Phase 282): without this, a downgrade and a new upgrade added the point twice.
    """
    UPDATE threat_check_session_windows AS sw
    SET points_possible = sw.points_possible - 1,
        points_scored = sw.points_scored - CASE WHEN sw.better_move_tier > 0 THEN 1 ELSE 0 END
    FROM threat_check_sessions AS s, threat_check_windows AS w
    WHERE s.id = sw.session_id
      AND w.id = sw.window_id
      AND s.status IN ('prepared', 'open')
      AND w.best_move_uci IS NOT NULL
    """,
    "ALTER TABLE threat_check_session_windows "
    "DROP CONSTRAINT ck_threat_check_session_windows_better_move",
    "ALTER TABLE threat_check_session_windows "
    "DROP CONSTRAINT ck_threat_check_session_windows_better_move_tier",
    "ALTER TABLE threat_check_session_windows DROP COLUMN better_move_at",
    "ALTER TABLE threat_check_session_windows DROP COLUMN better_move_tier",
    "ALTER TABLE threat_check_session_windows DROP COLUMN better_move_uci",
    "ALTER TABLE threat_check_windows DROP COLUMN best_move_uci",
)


def upgrade() -> None:
    for statement in UPGRADE_STATEMENTS:
        op.execute(sa.text(statement))


def downgrade() -> None:
    for statement in DOWNGRADE_STATEMENTS:
        op.execute(sa.text(statement))
