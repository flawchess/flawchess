# Lease skip repair, census: benchmark / lane

- work list size: 84422, counted: 84422
- window: games completed since 2026-07-03 UTC, guests and lichess-eval games excluded
- elapsed: 182 s

## Counts

- games in the work list: 84422
- games with anything to repair: 72840
- games with a skipped position (D-11): 72840
- skipped positions (rows with a move and no best move): 144091
- ... at ply <= 20: 24775
- ... answered by the confirmed opening cache, no search (includes P-5): 293
- games with an open line whose node 0 has no pv (D-12): 9290
- open flaw lines (`[]` or NULL) whose node 0 has no pv: 10883
- ... with node 0 at ply <= 20: 3
- ... of those, blob NULL (tier 4 pending): 0
- ... of those, node 0 scored as a mate (searched like the others): 122
- node-0 searches beyond the skipped positions (distinct rows): 56
- skipped positions, not cached, whose row before holds an eval and is not a phase or endgame-class entry (review F4: a possibly correct eval is replaced): 0
- P-4: games whose last played row is a phase or endgame-class entry: 2876
- games whose rows are not 0..max ply (review 1.3): 0

- searches for the stored state (skipped not cached + node 0): 143854
