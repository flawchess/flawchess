# Phase 290 UAT: open legs

None blocks the merge to `main`. **P1 to P3 come before or with the next release: a normal deploy of
`main` runs the conversion.** Every step on prod needs the owner's go. Details and reasons: `CONTEXT.md`,
"Steps on prod".

- **P1 done 2026-12-27, 22:20 to 22:27 UTC (owner's go):** 9,356,967 of 9,356,967 flaws read, 18,702,386 lines,
  **0 different**, exit 0, 376 s on 3 connections, the site stayed at 50 to 70 ms (`temp/290/p1_prod.log`). The two
  functions stay on prod until the migration drops them (undo: `--drop`). Lines written after the check are
  covered by the migration itself, which raises on anything the format cannot hold.
  Speed: packing alone takes 35 to 37 us per flaw on prod (six places in the table), so 330 to 350 s for all, plus about
  80 s for the rest (from the lab: 351 to 358 s in total, of which about 275 s packing). **Downtime: about 7
  minutes, plan for 8.** A repeat of the check must not overlap the release, it holds a shared lock on the table.
- **P2, right before the release: a dump of `game_flaws`** and a test restore in a local container.
  `temp/290/p2_dump.py prod`. Rehearsed on the lab's packed table: 1.29 GB, 48 s to dump, 69 s to restore, all
  9,626,440 rows with the same checksum. Prod's JSONB table is about seven times larger, so expect longer.
- **P3, the release (`/deploy`)** at a quiet hour, not between 00:00 and 02:30 UTC and not around
  04:00 UTC. Repeat the AC-12 query first; no other operator run may be active. Expected downtime: about
  7 minutes, plan for 8, more than the 4 to 6 the owner confirmed on 2026-12-27, so say so when asking. If it fails or stops: `CONTEXT.md` P3.
- **P4, after the release:** table and DB size (AC-11), `VACUUM (ANALYZE) game_flaws`, the health
  check (AC-10), Sentry, the query times of Train and Library, tier-4 lines being written.
- **L-1, dev and benchmark:** both still have the old columns, because 288's checkout runs on dev. After
  288 is rebased: `check_pv_line_packing.py` on each, then 290's statements by hand (Alembic would
  skip them, both DBs are past this migration). Until then this branch's code cannot run on them.
- **L-2, clean-up:** the containers `flawchess-290-lab` (volume `flawchess-290-lab`) and
  `flawchess-290-test`. The lab stays until P2 is done.
