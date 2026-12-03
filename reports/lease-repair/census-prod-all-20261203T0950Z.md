# Lease skip repair, census: prod / all

- work list size: 729015, counted: 729015
- window: games completed since 2026-07-03 UTC, guests and lichess-eval games excluded
- elapsed: 2084 s

## Counts

- games in the work list: 729015
- games with anything to repair: 465418
- games with a skipped position (D-11): 461713
- skipped positions (rows with a move and no best move): 925620
- ... at ply <= 20: 167558
- ... answered by the confirmed opening cache, no search (includes P-5): 21039
- games with an open line whose node 0 has no pv (D-12): 157342
- open flaw lines (`[]` or NULL) whose node 0 has no pv: 969022
- ... with node 0 at ply <= 20: 13680
- ... of those, blob NULL (tier 4 pending): 0
- ... of those, node 0 scored as a mate (searched like the others): 138980
- node-0 searches beyond the skipped positions (distinct rows): 735508
- skipped positions, not cached, whose row before holds an eval and is not a phase or endgame-class entry (review F4: a possibly correct eval is replaced): 362
- P-4: games whose last played row is a phase or endgame-class entry: 23542
- games whose rows are not 0..max ply (review 1.3): 0

- searches for the stored state (skipped not cached + node 0): 1640089
