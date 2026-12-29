# Phase 290 UAT: open legs

Merged and released on 2026-12-27. Details and reasons: `CONTEXT.md`, "Steps on prod".

- **P1 done 2026-12-27, 22:20 to 22:27 UTC (owner's go):** 9,356,967 of 9,356,967 flaws read, 18,702,386 lines,
  **0 different**, exit 0, 376 s on 3 connections, the site stayed at 50 to 70 ms (`temp/290/p1_prod.log`). The two
  functions stay on prod until the migration drops them (undo: `--drop`). Lines written after the check are
  covered by the migration itself, which raises on anything the format cannot hold.
  Speed: packing alone takes 35 to 37 us per flaw on prod (six places in the table), so 330 to 350 s for all, plus about
  80 s for the rest (from the lab: 351 to 358 s in total, of which about 275 s packing). **Downtime: about 7
  minutes, plan for 8.** A repeat of the check must not overlap the release, it holds a shared lock on the table.
- **P2 done 2026-12-27, 22:29 to 22:54 UTC:** dump 1.67 GB in 17.5 min, restored in 7 min into the lab, 9,356,967 rows;
  the rows of two users (42,783 flaws) have prod's checksum (`p2_prod.log`). The file stays in the main checkout,
  `temp/290/dump/game_flaws_prod.dump`; delete it once nobody needs the old state.
- **P3 done 2026-12-27, release #596, prod at `0680556ff`:** the API was down from 22:57:14 to 23:04:08 UTC, **6 min 54 s**;
  the app page stayed up except for about 2 s while Caddy was replaced (`p3_site.log`, `p3_deploy.log`).
- **P4 done 2026-12-27 except the query times:**
  - Every line equals the dump: checksums over (user, game, ply, both lines) in 17 groups of games, prod against the
    dump packed locally, all identical (`p4_dump_hash.txt`).
  - Size: AC-11 in `SUMMARY.md`. Health check exit 0, no WARN or FAIL (`p4_health.log`). Sentry: only 29 events of the
    502s that open pages got during the downtime, nothing from the backend. Workers write new lines.
  - `VACUUM (ANALYZE) game_flaws` done at 23:13 UTC (owner's go), 51 s, the site stayed up. The rewritten table had no
    visibility map before.
  - **Open, a few days later:** the mean times of the Train queries. Before, on JSONB (`pg_stat_statements`): own pool 139 ms
    (41,042 calls), the two other `missed_pv_lines` queries 54 and 45 ms, flaw filter 306 ms.
- **L-1 done 2026-12-27 (owner's go):** 288 took `main` in as a merge (not a rebase, the branch was pushed), `b7d9f1a3c5e8`
  follows `d3a7c5e9f1b2`. Both DBs were converted by hand with the migration's own code after a clean check run
  and a dump (main checkout, `temp/290/dump/`), `alembic_version` stayed at `d5b9f3a7c2e4`; checksums over all lines are the
  same before and after. Dev: 92,015 flaws, 119 MB to 19 MB. Benchmark: 5,948,736 flaws (4,813,220 lines,
  0 different), 6,149 MB to 1,011 MB, 87 s.
- **L-2 done 2026-12-28:** both containers, the volume and the worktree are removed. Logs, scripts and the three dumps are in the
  main checkout, `temp/290/`.
