# Phase 293 UAT: open legs

| # | Leg | Who | Status |
|---|---|---|---|
| L-1 | Prod repair of the Black-to-move games, **directly after the deploy**: until it has run, these games are shown one move off. Dry run, then `--limit 5 --write`, then `--write` (`scripts/repair_black_start_plies.py`, needs `bin/prod_db_tunnel.sh`). Expected: 561 games, 533 queued | owner decides | done 2027-01-02: 5 games, then 556; none skipped, 533 queued |
| L-2 | AC-4, after the workers have done the queue: share of analysed Black-to-move games with at least 20 plies that have a flaw, against White-to-move starts (5% and 92% on 2027-01-02). Then close `DATA-GAPS.md` #35 | Claude | done 2027-01-02: 97% against 94%, #35 closed |
| L-3 | "Play from here" on a real phone | owner | open |
