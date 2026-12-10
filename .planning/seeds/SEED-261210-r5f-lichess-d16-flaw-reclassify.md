---
id: SEED-261210-r5f
status: dormant
planted: 2026-12-10
planted_during: Phase 281 close (CONTEXT Deferred, D-16)
trigger_when: after Phase 281's prod move (UAT.md step 3), when `temp/entry-eval-move/d16-lichess-games-prod.txt` exists
scope: one small phase or a direct operator task. A reclassify path for lichess-eval games that reads stored evals (the full pass never runs on them), applied to the game ids the move script wrote. Writes prod data, so a DATA-GAPS entry and the higher-effort review apply
---

# SEED-261210-r5f: Reclassify the flaws of the lichess games the entry-eval move rewrote

Phase 281's move script fixes the entry rows of lichess-eval games per row from the PGN
(D-16): an entry value the old entry pass stored on row P moves to row P-1 when lichess left
row P-1 without a `%eval`. Flaws of those games were classified from the stored evals as they
stood, so a flaw next to a moved value can be wrong (classified on a value one ply off).

Size: prod dry run 950 games (`lichess_fixed`), about 360 where the moved row is not the last
move; benchmark 29,730 games. Most writes are on the final-position row, which no flaw reads.

Open: whether a stored-eval reclassify exists for lichess games (the import path classifies
from the PGN evals at import), and whether the benchmark games matter (their flaws feed §5
zones; a zone refresh after the reclassify).
