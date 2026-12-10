# Phase 265 UAT: owner legs

Open after the merge. Steps are in `docs/restore-runbook.md` "One-time setup".

| # | Check | Result |
|---|-------|--------|
| AC-7 | Manual run on the server | **pass**, 2026-11-28 20:20 UTC: `flawchess.dump.age` 6,030,136,548 bytes in 419 s, `umami.dump.age` 7,039,687 bytes, monthly copy 252 s, whole run 679 s. Dead tuples were not read before the run, so vacuum impact is not measured; right after it `game_positions` was 3.3% dead, `game_flaws` 16.8%, `games` 9.7%, and a 7 minute snapshot is too short to matter |
| AC-8 | Server key cannot delete; retention applies | **pass in substance**: probed 2026-11-28 with the same key from the owner's PC (hard delete `401 unauthorized`, retention `governance` 14 days out, see SUMMARY). Not repeated on the server itself |
| AC-9 | Restore drill of a real dump | **pass**, 2026-11-28: backup `2026-11-28T2020Z` restored in 738 s (download 290 s, restore 423 s). users 1583, games 1142890, max game id 3390776, identical to prod at the backup's start time; game_positions 77,019,255, game_flaws 8,018,156, game_best_moves 8,103,479; alembic head `c4e6a8b0d375` as on prod. Recovery time written into the runbook |
| AC-10 | Morning health check shows the backup as fresh after the first cron run | **pass**, read 2026-12-09 at the v2.33 close: the morning health check shows `PASS newest daily backup 2026-12-09T0015Z is 3h old` and 12 complete daily backups, so the 00:15 UTC cron runs. Before: cron installed 2026-11-28 20:35 UTC, first scheduled run 2026-11-29 00:15 UTC. Read from the PC right after the manual run: `PASS newest daily backup 2026-11-28T2020Z is 0h old`, `PASS monthly backup for 2026-11 present` |

The server runs rclone 1.76.0 from rclone.org (D-23). The memory of the `rclone` process during a run was
not watched.

Done already on 2026-11-28: B2 account, both buckets (governance retention, lifecycle rules), both keys,
PC config for the read-only key. Also done: age key pair (private key in 1Password, checked against the public key), server key in
1Password, master key rotated after it was shown in a chat session during setup.

Needs a release containing Phase 265 on the server first (the scripts arrive with a deploy).
