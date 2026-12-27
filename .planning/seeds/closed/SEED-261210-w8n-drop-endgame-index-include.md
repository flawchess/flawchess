---
id: SEED-261210-w8n
status: closed
planted: 2026-12-10
planted_during: Phase 281 (readers moved to a primary-key probe of row Q-1)
trigger_when: any time; check first that no query still reads eval_cp/eval_mate through `ix_gp_user_endgame_game`
scope: one migration (DROP and CREATE INDEX CONCURRENTLY on game_positions, a large table on prod) plus the model; check plans of the endgame span queries before and after
---

# SEED-261210-w8n: Drop INCLUDE(eval_cp, eval_mate) from ix_gp_user_endgame_game

Done 2026-12-27 on branch `chore/endgame-index-slim` (migration `b82ccfd602d7`), together with the idle
`ix_gp_full_hash_opening`. The open check is settled: every query that filters on `endgame_class`
(endgame repository, canonical slice SQL, benchmark SQL) aggregates game, class and ply only and takes the
eval by a primary-key probe, or reads the clock from the heap. The span queries stay index-only on
the slim index (dev, 1.5 M positions).

The INCLUDE columns served the old entry-eval lookup (`array_agg(eval ORDER BY ply)[1]` over
the span rows). Since Phase 281 the entry eval is read from the row before the span by a
primary-key probe, so the entry readers no longer use them (comment at
`app/models/game_position.py`, `ix_gp_user_endgame_game`). Dropping them shrinks the index and
its write cost on every eval write to an endgame row. First check whether any other reader
(per-class stats, insights, benchmark SQL) gets an index-only scan from them.
