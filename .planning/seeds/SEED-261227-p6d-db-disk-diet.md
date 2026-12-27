---
id: SEED-261227-p6d
status: promoted
planted: 2026-12-27
planted_during: question about removing the import backlog cap to save disk space
trigger_when: any time. Not urgent, prod disk was 48% full on 2026-12-27 (76 GB free, DB grows about 6 GB a month)
scope: one phase for the pv-line format (custom type, SQL predicates, raw SQL writes, prod backfill, table rewrite); the index work (section 2) is done
related: SEED-261210-w8n (drop the INCLUDE columns, closed)
---

# SEED-261227-p6d: Shrink the prod DB from 49 GB to about 28 GB without losing data

**Promoted:** section 1 is Phase 290 since 2026-12-27 (`phases/290-pack-pv-lines/`), merged the same day; the space on
prod comes free with the next release. Section 3 stays here.

All sizes are from prod on 2026-12-27 (DB 49 GB, 1.34 M games, 88.7 M positions, 9.4 M flaws).

## 1. Pack the pv lines in `game_flaws` (about 13 GB)

`allowed_pv_lines` and `missed_pv_lines` take about 14.5 GB, 30% of the DB. Reasons:

- JSONB repeats five keys and the nulls in every node (12 to 13 nodes a line).
- Odd nodes are defender placeholders. The gate reads only even nodes. About 3% of the lines (older
  ones) have real data in the odd nodes; nothing reads it.
- Not compressed: the average row is 1.8 KB, below the fixed ~2 KB TOAST trigger.
  `toast_tuple_target` does not lower that trigger (tested: 4% of rows compressed).

Proposal: `smallint[]`, three values per node: best, second, second move. Centipawns as they are
(seen range -10000 to 8269), mates as +/-(20000 + N), a move as 15 bits (from, to, promotion),
NULL where there is no value. `{}` replaces `[]`; SQL NULL keeps its meaning (not computed yet).

Measured on 49,102 dev flaws in temp tables (cached, 3 interleaved rounds):

| Format | Both blobs per flaw | Node-0 filter |
|---|---|---|
| JSONB today | 1,221 B | 42 ms |
| JSONB arrays without keys | 845 B | 35 ms |
| `smallint[]` | 146 B | 24 ms |

Python decode to today's dicts: 3.0 us a line, `json.loads` 4.8 us. LZ4 (when forced) reaches 3.5x
but made the filter about 25% slower.

To change: a TypeDecorator, the node-0 predicates in `train_pool.py` (also used in
`train_repository.py`), the raw SQL writes and `[]` sentinels in `eval_apply.py`, the repair scripts,
`retag_flaws.py`. Check `herring_pool` and `drill_item`. Some boundary tests store a non-integer `b`.

Prod: new columns, batched backfill (the retag did 4.76 M rows in 3h17m), then drop the old columns
and rewrite the table (`pg_repack` or `VACUUM FULL`, needs roughly 5 GB free). The rewrite also
rebuilds the table's bloated indexes, about 1.4 GB more.

## 2. Bloated and idle indexes (done, about 4.5 GB)

Bytes per entry on prod against a fresh build of the same key widths on dev:

| Index | Before | Prod B/entry | Fresh B/entry | Saves |
|---|---|---|---|---|
| `game_positions_pkey` | 4,745 MB | 56.1 | 31.5 | 2.1 GB |
| `ix_gp_user_endgame_game` (without INCLUDE) | 2,182 MB | 78.6 | 31.5 | 1.3 GB |
| `ix_game_positions_game_id` | 1,135 MB | 13.4 | 6.9 | 0.55 GB |
| `game_best_moves_pkey` | 332 MB | 40.2 | 22.5 | 0.15 GB |

- **Done on prod 2026-12-27**, DB 49 GB to 44 GB. Migration `b82ccfd602d7` (on `main`): the endgame
  index without INCLUDE as `ix_gp_user_endgame_span` (876 MB, SEED-261210-w8n), and
  `ix_gp_full_hash_opening` dropped (the live dedup reads `opening_position_eval`, only the finished
  `scripts/opening_cache_repair.py` and an archived backfill used it). Both were run by hand on prod
  before the release, so the migration has nothing left to do there.
- The other three rebuilt with `REINDEX INDEX CONCURRENTLY`, under 3 minutes in all, site up:
  `game_positions_pkey` 2,680 MB, `ix_game_positions_game_id` 599 MB, `game_best_moves_pkey` 198 MB.
  Compare with these sizes in a few months.
- The dev and benchmark DBs were already on the Phase 288 migrations, so Alembic skips
  `b82ccfd602d7` there; the same statements were run by hand on both. Phase 288 has to point the
  `down_revision` of `b7d9f1a3c5e8` at `b82ccfd602d7` when it takes in `main`.
- **The bloat comes back with new games.** The eval pass rewrites every row of a new game once, which
  adds a second entry to every index, and the freed space is not reused because later games have
  other keys. Dropping the INCLUDE columns does not change that: on 1.5 M dev positions 0.0% of the
  eval updates were HOT with them and 0.1% without, because the heap pages are full. It only makes the
  entries smaller (48 MB against 28 MB after one eval round). So the REINDEX is a one-time gain on the
  games stored so far, to be repeated now and then.
- The three hash indexes on `game_positions` (3.8 GB) may be bloated too, not measured.

## 3. Smaller items

- `games` heap (about 1.8 GB of 2.7 GB is free space): 47% of its pages are empty after the guest
  purge. New imports refill it, so a rewrite is optional.
- `opening_cache_audit` (490 MB): 2.2 M of 2.57 M rows say `screened_clean`. The model docstring calls
  it a permanent record, so this needs an owner decision (export and drop, or keep). It also costs an
  FK update on every game delete (2.6 ms on average).
- Docker on the server: 4.9 GB of images reported as reclaimable.

## Looked at, not waste

- `game_positions` heap: 71.5 rows a page at 109 B a row, already dense.
- PGNs: 1.7 GB, already compressed by TOAST.
- The import backlog cap: 87 users raised it, about 3.6 GB of games over the 1,000 limit. Removing
  the setting saves about 0.7 GB a month at most.
