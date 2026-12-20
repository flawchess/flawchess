---
id: SEED-261210-t2h
status: closed
closed: 2026-12-19
planted: 2026-12-10
planted_during: morning health check 2026-12-10 (canary k WARN on lichess-eval games), DATA-GAPS #31
trigger_when: next time the eval pipeline is touched, or when canary k warns on another long lichess game
scope: one small phase. Let the full pass evaluate the plies a lichess-eval game has no lichess eval for, then reclassify the flaws of those games. Writes prod data, so DATA-GAPS #31 and the higher-effort review apply
---

# SEED-261210-t2h: Engine evals for the tail of long lichess-eval games

> **Closed 2026-12-19, done as a direct fix** (deployed 2026-12-15, #555): the eval pass fills the rows lichess left
> empty, and the 15 games without flaw rows are repaired. The open questions are settled: fill only the empty rows,
> counts come from our flaw rows, no ply constant. The repair of the games with a partial gap is an operator run, tracked
> in DATA-GAPS #31.

Lichess's server analysis of a game stops after the first 200 plies (one prod game stops at
300). The PGN of a longer game has no `%eval` after that. Our pipeline treats a game with
`lichess_evals_at` set as analysed by lichess: the full pass never evaluates it (it only
fills PVs and best moves). Rows 200 and later keep no eval, except for an entry-pass row.

Two results, both found 2026-12-10 (DATA-GAPS #31):

- Coverage below `EVAL_COVERAGE_MIN` (0.90, games of more than about 222 plies):
  `classify_game_flaws` returns `GameNotAnalyzed`, so the game has **no flaw rows at all**.
  It still shows lichess's own mistake/blunder counts, which come from the import
  (`normalization.py`, the lichess `analysis` field). Canary k reads the counts against the
  evals and warns. Prod: 12 games.
- Coverage of 0.90 or more: flaw rows exist for plies 0 to 199, and nothing later is
  classified. No canary sees this, because a row without an eval implies no flaw. Prod: 20 games.

Benchmark DB: 0 of 1,098 long lichess-eval games (their rows hold our engine's evals).

## Direction

- The full pass (or a small dedicated lane) evaluates the movable rows of a lichess-eval game
  that have no eval, at the same depth as engine games, then classifies the game from the
  merged rows. The lichess plies stay lichess's; only the tail is ours. That mixes two
  sources in one game. The ES drop across ply 199 to 200 compares lichess's eval with ours,
  and the stored line convention (post-move) must be the same.
- Repair: re-queue the 32 prod games (list: `DATA-GAPS.md` #31 query), reclassify, and
  recount the count columns from the flaw rows, or decide to keep lichess's counts.

## Open

1. Fill the tail with our engine, or drop the game's analysis back to "engine game" and
   re-evaluate everything? The tail fill keeps lichess's evals as the rest of the product
   does. A full re-evaluation is simpler, but it moves these games out of the lichess-eval population.
2. Counts: after the reclassify, the count columns should come from our flaw rows, as
   canary f expects. Check what canary f does with these games today.
3. Is the cap always 200? 31 of 32 games stop at ply 200, one at 300 (game 2877749,
   imported 2026-10-03). Read lichess's analysis limits before coding a constant. Better,
   use none: fill whatever rows lack an eval.
