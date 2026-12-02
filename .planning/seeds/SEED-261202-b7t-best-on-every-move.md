---
id: SEED-261202-b7t
status: open
planted: 2026-12-02
planted_during: Phase 270, split out before implementation (D-17)
trigger_when: owner picks it up; Phase 270 (the strip's button row) should be merged first
scope: open. Best in the move-info strip on every main-line move that was not already the engine's best, not only on mistakes and blunders. The data source is the open question.
---

# SEED-261202-b7t: Best on every move, not only on mistakes and blunders

Split out of Phase 270 (SEED-261202-oqu) on 2026-12-02 as D-17, before any code was written.
Phase 270 ships the strip layout (headline on the full width, Best / Punish on a row under it).

## Why This Matters

Owner, 2026-12-02 (Phase 270 D-09): Best should be active on every move unless the move played was
already the best. An inaccuracy or a merely good move also has a better move worth seeing, and the
strip's button row now has room for it.

## What Was Established

Phase 270 planned to serve it from the stored engine line (`game_positions[ply].pv`, the line from the
position before move `ply`) through a new `GET /library/games/{game_id}/{ply}/best-line`. The data says
that does not work:

- Prod, 0.2% sample (2026-12-02): pv on about 16% of `game_positions` rows, and 99.5% of those are a
  mistake / blunder ply (the missed line) or the ply right after it (the refutation). Dev: 1,457 of
  96,927 pv rows are anywhere else. `game_positions.pv`'s model comment says the same.
- `best_move` (UCI, the PV's first move) is on about 94% of rows and already reaches the client in the
  game's eval points, with `best_move_tier` (`best` = played move equals `best_move`).
- So "Best where a stored line exists" adds almost only the reply right after a flaw, and never an
  inaccuracy.

## Options to settle

1. **Stored pv, else a one-move line from `best_move`.** Cheap, no request needed to decide availability.
   Most lines would be a single move; the live engine continues from there.
2. **Live Stockfish of the parent position** (was Phase 270's deferred item): a real line on every move,
   also on sidelines and unanalyzed games, at the cost of an engine search on press.
3. **Store a pv for every ply** in the drain (it already computes one per position for `best_move`):
   storage growth on `game_positions` plus a backfill. Biggest, but makes option 1 a full line.

Carried over from Phase 270 as acceptance criteria to rewrite once the source is chosen: Best available
on an inaccuracy and a good move, not on a best / gem / great move, ply 0 or off the main line; inside a
non-flaw Best line the strip shows that move's info headline ("Nf3 ?!: Inaccuracy").

## Related

- `.planning/phases/270-explain-strip-button-row/CONTEXT.md` (D-09 to D-11, D-17)
- `frontend/src/lib/explainBar.ts`, `frontend/src/hooks/analysis/useExplainBar.ts`
- `app/repositories/library_repository.py` (`fetch_tactic_lines`), `app/models/game_position.py`
