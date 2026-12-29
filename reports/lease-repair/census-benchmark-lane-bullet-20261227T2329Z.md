# Lease skip repair, census: benchmark / lane-bullet

- selector: skipped
- work list size: 90617, counted: 90617
- window: games completed since 2026-07-03 UTC, guests and lichess-eval games excluded
- elapsed: 131 s

## Counts

- games in the work list: 90617
- games with anything to repair: 48415
- games with a skipped position (D-11): 48415
- skipped positions (rows with a move and no best move): 98896
- ... at ply <= 20: 16054
- ... answered by the confirmed opening cache, no search (includes P-5): 134
- games with an open line whose node 0 has no pv (D-12): 7596
- open flaw lines (`[]` or NULL) whose node 0 has no pv: 8819
- ... with node 0 at ply <= 20: 979
- ... of those, blob NULL (tier 4 pending): 0
- ... of those, node 0 scored as a mate (searched like the others): 81
- node-0 searches beyond the skipped positions (distinct rows): 3
- skipped positions, not cached, whose row before holds an eval and is not a phase or endgame-class entry (review F4: a possibly correct eval is replaced): 0
- P-4: games whose last played row is a phase or endgame-class entry: 2599
- games whose rows are not 0..max ply (review 1.3): 0

- searches for the stored state (skipped not cached + node 0): 98765
