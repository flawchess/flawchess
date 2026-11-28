# Phase 265 UAT: owner legs

Open after the merge. Steps are in `docs/restore-runbook.md` "One-time setup".

| # | Check | Runbook step | Result |
|---|-------|--------------|--------|
| AC-7 | Manual run on the server completes. Record: size of `flawchess.dump.age`, duration, `n_dead_tup` of `game_positions` / `game_flaws` / `games` before and at the end of the run | 5 | |
| AC-8 | `rclone deletefile --b2-hard-delete` with the server key is refused; a file shows a retention date 14 days out (365 in monthly) | 5 | |
| AC-9 | `bin/restore_drill.sh` on a real dump passes; counts are close to prod; total time written into the runbook as the recovery time | 7 | |
| AC-10 | The morning after the cron is installed, the health check shows `PASS newest daily backup` | 6 | |

Also to watch on the first run, from the review: memory of the `rclone` process (`ps -o rss -C rclone`),
and that the server has rclone from rclone.org (apt's 1.60 cannot use the key, D-23).

Done already on 2026-11-28: B2 account, both buckets (governance retention, lifecycle rules), both keys,
PC config for the read-only key. Open on the PC: `AGE_IDENTITY_CMD` in `~/.config/flawchess/backup.conf`,
the age key pair, and moving the server key from `~/.config/flawchess/server-rclone.conf.for-1password`
into 1Password. The master key was shown in a chat session during setup: generate a new one.

Needs a release containing Phase 265 on the server first (the scripts arrive with a deploy).
