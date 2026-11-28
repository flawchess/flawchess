---
id: SEED-261128-hlo
status: promoted
planted: 2026-11-28
planted_during: explore session after the 2026-11-28 quality assessment (finding F-01), no active phase
trigger_when: next free phase slot; this is the top open finding of three quality reports running, so pick it up before any further backfill or retag that rewrites millions of prod rows
scope: small phase (about 1 day plus the owner's one-time B2 account setup); the first manual dump run sizes it properly (compressed size, duration, vacuum impact)
---

# SEED-261128-hlo: Offsite, tamper-resistant, restore-tested DB backups on Backblaze B2

Add a nightly encrypted logical dump of the production Postgres to Backblaze B2. B2 is a second provider, and the setup makes the dumps tamper-resistant and regularly restore-tested. It sits next to the existing Hetzner snapshots, not in place of them. The aim is to move disaster recovery from grade C to at least B, and to close the gaps a same-provider 7-day snapshot leaves open.

**Promoted 2026-11-28 to Phase 265** (`.planning/ROADMAP.md`, `.planning/phases/265-offsite-db-backups/CONTEXT.md`). The open questions below are settled there as D-07 to D-18.

## Why This Matters

The only backup today is Hetzner's automatic daily whole-server snapshot with 7-day rolling retention (`README.md` "Backups & Recovery"). The 2026-11-28 quality assessment rates disaster recovery **C** for the third report running (F-01, `reports/quality-assessment/flawchess_quality_assessment_2026-11-28.md` §4.12). The gaps:

1. **Bad data noticed late.** Backfills and retags rewrite millions of rows. Damage found on day 8 has no recovery path today, apart from ad hoc 2026-10-04 dumps in the developer's gitignored `temp/`.
2. **Losing the Hetzner account.** Suspension, a billing problem or a compromised login takes the server and its snapshots together. A Hetzner Storage Box has the same weakness.
3. **A compromised server deletes its own backups** if it holds credentials that allow deleting.
4. **No restore has ever been tested**, and there is no recovery time target. This is the largest real gap.

## What Was Established (2026-11-28)

- Prod DB size from the prod MCP: **42 GB** in total, about 30 GB of table data and the rest indexes, which a dump does not contain.
  - `game_flaws`: 16 GB data, 1.6 GB indexes
  - `game_positions`: 8.3 GB data, 10 GB indexes
  - `games`: 4.0 GB
  - `opening_position_eval`: 0.6 GB
  - `game_best_moves`: 0.35 GB
  - `opening_cache_audit`: 0.35 GB
- Umami runs in the same Postgres instance (`umami` database, `docker-compose.yml`), so the backup must cover two databases plus the roles.
- Server: Hetzner CPX42 (8 vCPU, 16 GB RAM, 160 GB NVMe), a scheduled reboot seen around 02:15 UTC (see the memory "Prod scheduled reboot"), and a history of Postgres OOM kills (`docker-compose.yml` comments). Long extra processes on the box are a cost.
- Prices, checked 2026-11-28 by web search. Verify at signup.
  - Backblaze B2 pay-as-you-go: **$6.95 per TB per month**, first 10 GB free. Egress is free up to 3× the stored amount. No minimum storage period. Object Lock is available in governance and compliance modes.
  - Hetzner Storage Box BX11 (1 TB): about €3.20 a month. Rejected, see below.
  - Cloudflare R2: about $15 per TB with free egress. Rejected, see below.

## Decisions

Owner decisions, 2026-11-28:

- **Provider: Backblaze B2 (EU region).** Losing the Hetzner account is a risk worth covering, which rules out a Storage Box.
- **Losing up to 24 hours of data is acceptable**, so no point-in-time recovery or WAL archiving. That covers remote-worker evals and user activity since the last dump. Game imports can be re-run.
- **Retention: 14 daily dumps and 12 monthly dumps.**

Claude's suggestions, accepted in the session and still open to `/grill-me`:

- **Two buckets, `daily` and `monthly`, each with its own default Object Lock period and lifecycle rule.** B2 sets retention and lifecycle per bucket and by age, not by count, so separate buckets are much simpler than per-file lock dates. The monthly copy is the **first successful dump of the month**, not strictly the 1st, so a failed run on the 1st doesn't leave a month without a copy. The server needs list permission to check for this.
- **Object Lock in governance mode, not compliance mode.** The server's key has no permission to bypass governance, so a compromised server still can't delete or shorten retention. The owner's master key can still remove a bad upload. Compliance mode would lock a mistake in place, and billed, for up to a year.
- **The server key can write and list but not delete.**
- **Client-side encryption with `age` using a public key.** The private key stays in 1Password and is never on the server, so a compromised server cannot read old dumps. The dumps contain emails and password hashes.
- **Stream the dump straight to B2** with no local copy on disk.

## The Idea

1. **Nightly dump** from a host cron, scheduled clear of the 02:15 UTC reboot, through `docker exec` on the `db` container:
   - `pg_dump -Fc --compress=zstd` for `flawchess` and for `umami`
   - `pg_dumpall --globals-only` for the roles
   - each piped through `age -r <pubkey>` and streamed to the `daily` bucket
2. **Monthly copy:** the first successful run of a month also writes its dumps to the `monthly` bucket.
3. **Retention by bucket:**
   - `daily`: a default lock of 14 days and a lifecycle rule that deletes after about 14 days.
   - `monthly`: a default lock of about 12 months and a matching lifecycle rule.
   - Exact day counts are to be settled so that the 14th dump and the 12th monthly copy are still there.
4. **Freshness check:** add a check to `bin/health_check.sh`, run from the owner's PC by the morning health check, using a separate read-only B2 key. It **FAILs if the newest `daily` object is older than about 26 hours**, and warns if the current month has no `monthly` object by the 2nd. B2 expiry is age-based, so if the cron dies unnoticed every daily dump expires after 14 days. That makes the freshness check part of the design, not an extra.
5. **Restore runbook and drill:** write `docs/restore-runbook.md`, covering download, decrypt, `pg_restore` into a throwaway container, and checks (row counts of the main tables and max `games.id` compared with prod). Run the first drill as part of the phase and record how long it takes as the recovery time target. Repeat the drill monthly on the owner's PC.
6. **Docs:** update the README "Backups & Recovery" section and the production runbook.

### Alternatives set aside

- **Hetzner Storage Box:** cheaper per TB, but it does not cover losing the Hetzner account (owner decision above).
- **Cloudflare R2:** the price difference is cents at this size, but B2 is cheaper and its Object Lock is well proven for backups.
- **pgBackRest or WAL-G with WAL archiving:** would shrink the loss window to minutes, but adds an always-running process to tune and watch on a server that has been OOM-killed. A 24-hour loss window is accepted. Revisit only if that changes.
- **restic or borg deduplication:** compressed dumps barely deduplicate, and the storage bill is about $2 a month.
- **Leaving `game_positions` data out of the dump:** it can be rebuilt from the PGNs and would save about a quarter of the size, but a full rebuild makes restore far slower. Not worth it at this price.

## Open Questions

- What are the real compressed dump size and duration for `flawchess`? The estimate is about 10 GB and 20–30 minutes; measure it with one manual run. Is a single `-Fc` stream fast enough, or is a parallel `-Fd -j` dump needed? A directory-format dump can't be streamed as one file.
- Does the dump's long consistent snapshot hold back vacuum enough to matter while the eval fleet is writing? Check dead tuples during the first run.
- Which upload tool: `rclone rcat` against B2's native API, or the S3-compatible CLI? Either way, confirm it works with a key that has no delete permission and with bucket default Object Lock. Does the cron need anything installed on the host, or can it run from a small container?
- What exact lock and lifecycle day counts keep 14 daily and 12 monthly dumps without gaps at the edges?
- Where do the keys live: the private `age` key in 1Password, the server's write key in `.prod.env` or a root-only file, and the read-only key on the owner's PC? What is the procedure if a key is lost?
- Should the backup cron report a success or failure check-in to Sentry (cron monitor), or is the B2 freshness check enough on its own?
- Should the restore drill be scripted (`bin/restore_drill.sh`) or stay a manual runbook? How is the monthly drill remembered: a morning health check reminder, or a scheduled task?

## Cost Notes

- Storage: about 26 dumps × about 10 GB, roughly 260 GB, at $6.95 per TB is **about $1.80 a month**. Umami and the roles are negligible.
- Egress for a monthly restore drill (about 10 GB) is within the free 3× allowance.
- One-time owner work: create the B2 account, the two buckets with Object Lock (which must be enabled when a bucket is created), the scoped application keys, and the `age` keypair.

## Related

- `reports/quality-assessment/flawchess_quality_assessment_2026-11-28.md`: F-01, §4.12 Disaster recovery
- `README.md`: "Backups & Recovery"
- `docs/production-runbook.md`: infra notes and the Postgres major-upgrade note (a dump and restore path)
- `bin/health_check.sh`, `bin/morning_health_check.sh`: where the freshness check plugs in
- Memories: "Prod scheduled reboot", "Prod max_connections=50" (the dump uses one connection), ".env files are off limits" (key placement needs the owner)
