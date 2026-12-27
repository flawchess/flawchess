# Phase 290 UAT: open legs

None blocks the merge to `main`. **P1 to P3 come before or with the next release: a normal deploy of
`main` runs the conversion.** Every step on prod needs the owner's go. Details and reasons: `CONTEXT.md`,
"Steps on prod".

- **P1, before the release: every prod line through the conversion functions.** From the main checkout,
  tunnel open: `scripts/check_pv_line_packing.py --db prod --install`, then `--db prod --connections 3`.
  Expected: all flaws read, 0 different, exit 0. It also gives prod's real speed, which settles the
  downtime estimate (lab: 309 s for pack and unpack on 3 connections beside a running game). It holds a
  shared lock on the table for its whole run, so the release must not start before it has ended.
  Undo: `--drop`.
- **P2, right before the release: a dump of `game_flaws`** and a test restore in a local container.
  `temp/290/p2_dump.py prod`. Rehearsed on the lab's packed table: 1.29 GB, 48 s to dump, 69 s to restore, all
  9,626,440 rows with the same checksum. Prod's JSONB table is about seven times larger, so expect longer.
- **P3, the release (`/deploy`)** at a quiet hour, not between 00:00 and 02:30 UTC and not around
  04:00 UTC. Repeat the AC-12 query first; no other operator run may be active. Expected downtime: 5 to
  8 minutes, more than the 4 to 6 the owner confirmed on 2026-12-27, so say so when asking. If it fails or stops: `CONTEXT.md` P3.
- **P4, after the release:** table and DB size (AC-11), `VACUUM (ANALYZE) game_flaws`, the health
  check (AC-10), Sentry, the query times of Train and Library, tier-4 lines being written.
- **L-1, dev and benchmark:** both still have the old columns, because 288's checkout runs on dev. After
  288 is rebased: `check_pv_line_packing.py` on each, then 290's statements by hand (Alembic would
  skip them, both DBs are past this migration). Until then this branch's code cannot run on them.
- **L-2, clean-up:** the containers `flawchess-290-lab` (volume `flawchess-290-lab`) and
  `flawchess-290-test`. The lab stays until P2 is done.
