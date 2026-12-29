"""Reset one user's Train state so a schedule test can start from a clean slate.

WHY THIS EXISTS
    ``app/core/dev_clock.py`` lets local dev shift the clock the Train
    endpoints compute against, so the calendar-shaped behaviour (weekday mask,
    session expiry, the spaced-repetition due-date ladder, Mon-start streak
    weeks) can be exercised in one sitting instead of over real days. The
    catch: rows written while the clock is shifted persist with the SHIFTED
    dates. Travel a month forward, solve a few sessions, then reset the
    offset, and the user is left with drill items due in the future and a
    streak snapshot settled past today. This wipes that back to zero.

WHAT IT DELETES / RESETS (for ONE user)
    - ``drill_solves``  — deleted (cascades from drill_sessions anyway; deleted
      explicitly so the counts printed are honest).
    - ``drill_sessions`` — deleted.
    - ``drill_items``   — deleted. The pool is re-materialised from the user's
      own qualifying blunders on the next ``POST /train/sessions``, so this
      loses only spaced-repetition progress, never game/flaw data.
    - ``blunder_check_sessions`` — deleted, with their windows and answers
      (FK cascade; windows are counted in the report). Bug fix: these were left
      behind, so a session completed under a forward-shifted clock kept its
      future ``expires_on`` and the Train page went on showing "Done today"
      for Blunder Check after the reset, however the clock was moved.
    - ``threat_check_sessions`` — deleted, with their session windows and
      answers (FK cascade), and the ``threat_check_windows`` prepared for this
      user's own games. Bug fix: Threat Check (Phase 273) was left out, so a
      reset kept its open session and its windows graded under older rules.
      The shared pool and the remembered anchor rejections belong to no user;
      ``--threat-check-pool`` clears them too (dev / benchmark only).
    - ``sparring_games`` — deleted, with their turns (FK cascade). The played games stay in the
      Library as ordinary bot games.
    - ``sparring_belts`` — deleted (they would survive their games otherwise).
    - ``train_settings`` — the per-day tick snapshot columns
      (``streak_count``, ``shield_level``, ``streak_settled_through``,
      ``pool_eligible_since``, ``streak_credited_on``) reset to 0/0/NULL/NULL/NULL.
      ``streak_credited_on`` (Phase 251) is the per-day idempotency key of the
      eager streak credit; left behind, a dev account reset mid-day could never
      be credited for that day again, breaking repeatable UAT. The watermark is
      derived state, not a user setting, so a clean slate must clear it too
      — leaving a stale ``pool_eligible_since`` behind would let a
      time-travelled run silently treat "the OLD material-discovery date" as
      still valid after the drill_items that earned it were just deleted.
      Phase 222 (TRAINBOT-05, D-13): the two bot-onboarding "seen"
      timestamps (``intro_seen_at``, ``sr_explained_at``) are ALSO reset to
      NULL here, and Phase 240 (D-10) resets the ``reveal_tour_stage`` counter
      to 0, so every stepper and every reveal-tour part replays on the next
      session — without this, each one shows exactly once per account, ever.
      ``timezone``/``weekday_mask``/``puzzles_per_session`` are DELIBERATELY
      kept: they are the schedule under test, and re-picking them in the UI
      after every reset would be pure friction. Pass ``--reset-settings`` to
      drop the row entirely and get the D-06/D-07/D-08 defaults back on next
      touch.

    Nothing outside these tables is touched — no games, positions, flaws,
    or evals.

DB target (per CLAUDE.md), selected with ``--db``:
    dev:       localhost:5432  (flawchess-dev Docker compose) — the usual target
    benchmark: localhost:5433
    prod:      localhost:15432 via ``bin/prod_db_tunnel.sh``. Allowed, but ONLY
               ever for a single explicitly named ``--user-id`` (the script has
               no "all users" mode and refuses a non-positive id), and only
               after an explicit confirmation: interactively you must type the
               user id back, non-interactively you must pass ``--yes``. This is
               destructive, unrecoverable state — a support/debug reset of one
               account, never a bulk operation.

Usage:
    # Show what would be deleted, touch nothing:
    uv run python scripts/reset_train_state.py --user-id 1 --dry-run

    # Reset Train progress, keep the schedule settings:
    uv run python scripts/reset_train_state.py --user-id 1

    # Also drop the settings row (back to first-touch defaults):
    uv run python scripts/reset_train_state.py --user-id 1 --reset-settings

    # One user on production (tunnel must be running):
    bin/prod_db_tunnel.sh
    uv run python scripts/reset_train_state.py --db prod --user-id 28 --dry-run
    uv run python scripts/reset_train_state.py --db prod --user-id 28 --yes
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

# Bootstrap project root so `app.*` imports resolve when running as a script.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.core.config import db_url_for_target  # noqa: E402
from app.models.blunder_check import BlunderCheckSession, BlunderCheckWindow  # noqa: E402
from app.models.drill_item import DrillItem  # noqa: E402
from app.models.drill_session import DrillSession  # noqa: E402
from app.models.drill_solve import DrillSolve  # noqa: E402
from app.models.sparring import SparringBelt, SparringGame  # noqa: E402
from app.models.threat_check import (  # noqa: E402
    ThreatCheckAnchorRejection,
    ThreatCheckSession,
    ThreatCheckWindow,
)
from app.models.train_settings import TrainSettings  # noqa: E402

# Importing ANY `app.models.*` submodule executes `app/models/__init__.py`,
# which registers `Game`/`GamePosition` (a relationship() pair) but NOT `User`.
# The first ORM-level delete()/update() below forces a full
# configure_mappers(), which then trips over `games.user_id`'s FK to a `users`
# table that is absent from the metadata (NoReferencedTableError). Registering
# User (and OAuthAccount, which User.oauth_accounts resolves by name) closes
# the gap. Unused at runtime — imported for the side effect only.
from app.models.oauth_account import OAuthAccount  # noqa: E402, F401
from app.models.user import User  # noqa: E402, F401

# "prod" is selectable, but only under the single-user + confirmation guard in
# _guard_prod() — see the module docstring.
ALLOWED_DB_TARGETS = ("dev", "benchmark", "prod")


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Reset one user's Train (drill) state for local schedule testing.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--user-id", type=int, required=True, help="Numeric users.id to reset.")
    parser.add_argument(
        "--db",
        choices=ALLOWED_DB_TARGETS,
        default="dev",
        help="DB target (default: dev). 'prod' needs bin/prod_db_tunnel.sh running "
        "and is restricted to one --user-id plus a confirmation (see --yes).",
    )
    parser.add_argument(
        "--yes",
        action="store_true",
        help="Skip the interactive confirmation on --db prod. Required when running "
        "against prod without a TTY. Ignored for dev/benchmark.",
    )
    parser.add_argument(
        "--reset-settings",
        action="store_true",
        help="Also delete the train_settings row (timezone/weekday mask/session size "
        "return to first-touch defaults). Without this, only the streak snapshot resets.",
    )
    parser.add_argument(
        "--threat-check-pool",
        action="store_true",
        help="Also delete the shared Threat Check pool (every prepared window) and the "
        "remembered anchor rejections, e.g. after a grader rule change. Not per user, "
        "so refused on --db prod.",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Report the row counts that WOULD be affected, then exit without writing.",
    )
    return parser.parse_args()


def _guard_prod(args: argparse.Namespace) -> str | None:
    """Return a refusal message if this prod invocation is not allowed, else None.

    Two conditions, both about blast radius. First, the reset must name exactly
    one real user: argparse already makes ``--user-id`` required, but this
    re-asserts it locally so a future "reset everyone" convenience can't silently
    inherit prod access. Second, prod deletions are unrecoverable (the drill pool
    re-materialises, spaced-repetition history does not), so they need an
    explicit ack: type the user id back, or pass ``--yes`` when there's no TTY.
    """
    if args.db != "prod" or args.dry_run:
        return None
    if not isinstance(args.user_id, int) or args.user_id <= 0:
        return "Refusing --db prod: a single positive --user-id is required."
    if args.yes:
        return None
    if not sys.stdin.isatty():
        return "Refusing --db prod: no TTY to confirm on. Re-run with --yes."
    print(
        f"\nAbout to DELETE the Train state of user {args.user_id} on PRODUCTION.\n"
        "This cannot be undone. Type the user id to confirm, anything else aborts."
    )
    if input("user id: ").strip() != str(args.user_id):
        return "Aborted: confirmation did not match."
    return None


async def _count_rows(session: AsyncSession, user_id: int) -> dict[str, int]:
    """Return the current per-table Train row counts for one user."""
    counts: dict[str, int] = {}
    counts["drill_items"] = (
        await session.execute(
            select(func.count()).select_from(DrillItem).where(DrillItem.user_id == user_id)
        )
    ).scalar_one()
    counts["drill_sessions"] = (
        await session.execute(
            select(func.count()).select_from(DrillSession).where(DrillSession.user_id == user_id)
        )
    ).scalar_one()
    counts["drill_solves"] = (
        await session.execute(
            select(func.count()).select_from(DrillSolve).where(DrillSolve.user_id == user_id)
        )
    ).scalar_one()
    counts["blunder_check_sessions"] = (
        await session.execute(
            select(func.count())
            .select_from(BlunderCheckSession)
            .where(BlunderCheckSession.user_id == user_id)
        )
    ).scalar_one()
    counts["blunder_check_windows"] = (
        await session.execute(
            select(func.count())
            .select_from(BlunderCheckWindow)
            .where(BlunderCheckWindow.user_id == user_id)
        )
    ).scalar_one()
    counts["threat_check_sessions"] = (
        await session.execute(
            select(func.count())
            .select_from(ThreatCheckSession)
            .where(ThreatCheckSession.user_id == user_id)
        )
    ).scalar_one()
    counts["threat_check_windows (own)"] = (
        await session.execute(
            select(func.count())
            .select_from(ThreatCheckWindow)
            .where(ThreatCheckWindow.prepared_for_user_id == user_id)
        )
    ).scalar_one()
    counts["sparring_games"] = (
        await session.execute(
            select(func.count()).select_from(SparringGame).where(SparringGame.user_id == user_id)
        )
    ).scalar_one()
    counts["sparring_belts"] = (
        await session.execute(
            select(func.count()).select_from(SparringBelt).where(SparringBelt.user_id == user_id)
        )
    ).scalar_one()
    counts["train_settings"] = (
        await session.execute(
            select(func.count()).select_from(TrainSettings).where(TrainSettings.user_id == user_id)
        )
    ).scalar_one()
    return counts


async def _reset_threat_check(session: AsyncSession, user_id: int, *, pool: bool) -> None:
    """Delete the user's Threat Check sessions and own windows; with `pool`, every prepared
    window and anchor rejection (shared, not per user)."""
    # Session windows and answers go with their session (ON DELETE CASCADE).
    await session.execute(delete(ThreatCheckSession).where(ThreatCheckSession.user_id == user_id))
    if pool:
        await session.execute(delete(ThreatCheckWindow))
        await session.execute(delete(ThreatCheckAnchorRejection))
        return
    await session.execute(
        delete(ThreatCheckWindow).where(ThreatCheckWindow.prepared_for_user_id == user_id)
    )


async def _reset(session: AsyncSession, user_id: int, *, reset_settings: bool) -> None:
    """Delete the user's drill state and clear (or drop) their settings row."""
    await session.execute(delete(DrillSolve).where(DrillSolve.user_id == user_id))
    await session.execute(delete(DrillSession).where(DrillSession.user_id == user_id))
    await session.execute(delete(DrillItem).where(DrillItem.user_id == user_id))
    # Windows and answers go with their session (ON DELETE CASCADE).
    await session.execute(delete(BlunderCheckSession).where(BlunderCheckSession.user_id == user_id))
    # The turns go with their game; the Library games stay.
    await session.execute(delete(SparringGame).where(SparringGame.user_id == user_id))
    await session.execute(delete(SparringBelt).where(SparringBelt.user_id == user_id))
    if reset_settings:
        await session.execute(delete(TrainSettings).where(TrainSettings.user_id == user_id))
    else:
        await session.execute(
            update(TrainSettings)
            .where(TrainSettings.user_id == user_id)
            .values(
                streak_count=0,
                shield_level=0,
                streak_settled_through=None,
                pool_eligible_since=None,
                # Phase 251: the per-day credit key is part of the tick snapshot.
                streak_credited_on=None,
                # Phase 222 (TRAINBOT-05, D-13/RESEARCH Finding I): without
                # clearing these, a dev account can see each onboarding
                # stepper exactly once, ever, making iterative UAT of the
                # intro/reveal-tour/SR-explanation flows impossible without
                # bin/reset_db.sh (forbidden without explicit permission).
                # Phase 240 (D-10): the tour stage counter resets to 0.
                intro_seen_at=None,
                sr_explained_at=None,
                reveal_tour_stage=0,
            )
        )


async def main() -> int:
    args = _parse_args()
    engine = create_async_engine(db_url_for_target(args.db), pool_pre_ping=True)
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    try:
        async with session_factory() as session:
            before = await _count_rows(session, args.user_id)
            print(f"Train state for user {args.user_id} on --db {args.db}:")
            for table, count in before.items():
                print(f"  {table:<22} {count}")
            if args.dry_run:
                print("\n--dry-run: nothing written.")
                return 0
            if args.threat_check_pool and args.db == "prod":
                print("\nRefusing --threat-check-pool on --db prod: the pool is shared.")
                return 1
            if sum(before.values()) == 0 and not args.threat_check_pool:
                print("\nNothing to reset.")
                return 0
            refusal = _guard_prod(args)
            if refusal is not None:
                print(f"\n{refusal}")
                return 1
            await _reset(session, args.user_id, reset_settings=args.reset_settings)
            await _reset_threat_check(session, args.user_id, pool=args.threat_check_pool)
            await session.commit()
            after = await _count_rows(session, args.user_id)
            settings_note = "deleted" if args.reset_settings else "streak snapshot cleared"
            print(f"\nReset done (train_settings: {settings_note}). Remaining rows:")
            for table, count in after.items():
                print(f"  {table:<22} {count}")
    finally:
        await engine.dispose()
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
