# Phase 278 UAT legs open after merge

- **U-1 (owner, prod after the deploy).** With an account that has mostly or only bot games:
  Library Games and Flaws show the bot games under the defaults; Openings, Endgames Games and
  Library Stats show "No rated games against humans" (or the human-only numbers) until "Include bot
  games in statistics" is on, then include the bot games; the pointer line at the end of each filter
  panel matches the setting.
- **U-2 (before Phase 273 merges).** Re-point Phase 273's migration `1d97bdf0d10d` to
  `down_revision = "e8b2c6f4a913"`; `alembic heads` must print one head.
