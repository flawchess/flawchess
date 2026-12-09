# Phase 274 UAT: legs open after the merge

**Status 2026-12-09:** U-1 done on prod (search and relink ran 2026-12-05; 0 NULL last-move lines left, DATA-GAPS #23 done, #24 done on prod). U-3 met: canary i reads 0 on both eval sources since 2026-12-06. Benchmark relink and tier-4 rebuild done 2026-12-09 (856 lines, 0 left NULL or empty, all in armed lane games; the lane's 32,627 NULL last-move lines are in unarmed games, which tier 4 on the lane never walks). Open: U-2 and U-4.

These run after the deploy. None blocks the merge.

## U-1 Backlog repair on prod (AC-9, owner go)

Only after the deploy: without D-7 live, tier 4 turns the NULLed lines back into `[]` and
the games leave the repair's scope. From the main checkout, with the prod tunnel open
(`bin/prod_db_tunnel.sh`):

```bash
uv run python scripts/repair_terminal_lines.py census --db prod --pass search
uv run python scripts/repair_terminal_lines.py repair --db prod --pass search --engines 16
uv run python scripts/repair_terminal_lines.py census --db prod --pass relink
uv run python scripts/repair_terminal_lines.py repair --db prod --pass relink
```

Expected: search about 4,613 searches, minutes, exit 0 (failed-search share <= 2%);
relink no search, about 29k lines NULLed (#24; census 29,212, 1,106 lichess-eval).
Expect a tier-4 backlog spike: about 29k games re-enter its lottery. Reports under `reports/terminal-line-repair/`.
A rerun lists only failed searches and new games. Tier 4 then rebuilds the NULL lines over
the following days (lottery-driven, no ETA).

Benchmark (#24 only, no search): `repair --db benchmark --pass relink` after the benchmark
lane runs the deployed code; its 32,630 NULL last-move lines need no repair, tier 4 now
builds them.

## U-2 Forward fix live (AC-9)

A day after the deploy, lichess-eval games analysed since then have a final-row pv on every
last-move flaw whose final board is not game-over:

```sql
SELECT count(*) AS last_move_flaws,
       count(*) FILTER (WHERE COALESCE(gp.pv, '') = '') AS without_final_pv
FROM game_flaws f
JOIN games g ON g.id = f.game_id AND g.user_id = f.user_id
JOIN game_positions gp ON gp.user_id = f.user_id AND gp.game_id = f.game_id AND gp.ply = f.ply + 1
WHERE g.lichess_evals_at IS NOT NULL AND gp.move_san IS NULL
  AND g.full_evals_completed_at > '<deploy time>';
```

`without_final_pv` should be about the stalemate share (about 10%), not 100%.

## U-3 Canary i (AC-9)

Some days after U-1 and tier 4 have run, the morning health check's line "flaws without a
stored line after the flawed move" drops for both eval sources (lichess-eval from about
0.68%), and the share of last-move `[]` lines with a walkable final-row pv reads near 0. The threshold reset stays with Phase 272 AC-12.

## U-4 Owner spot-check (D-6)

Open a few repaired games on /analysis (last move a blunder, then resignation): the Punish
line shows the refutation, and the allowed-tactic tag (once tier 4 has rebuilt the line)
makes sense next to the lichess eval of that move.
