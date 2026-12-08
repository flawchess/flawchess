---
id: SEED-261208-t5w
status: closed
closed: 2026-12-08
planted: 2026-12-08
planted_during: explore session during Phase 273 (Threat Check MVP), from the owner's note that the Train Archive still shows flaws before the move
trigger_when: promoted on the day it was planted; no dependency on other work
scope: one small phase. The Archive card draws the board of the Flaws-tab card (Phase 277); the archive API gains the post-move board, the best move, the reply move and the gated tactic depths, and drops the pre-move board and the arriving move. No migration.
---

# SEED-261208-t5w: The Train Archive card shows the position after the flaw, like the Flaw card

The Train Archive card (Mastered and Parked lists) is the last list card that shows a flaw on the
position before the move, with the played move as a severity-coloured arrow. It moves to the board
the Flaw card on the Flaws tab has shown since Phase 277: the position after the move, the move as a
from/to tint with the severity badge, a green arrow for the move that should have been played and a
blue arrow for the opponent's reply, each with its tactic depth.

Promoted 2026-12-08 to Phase 279 (`.planning/phases/279-train-archive-post-move-board/`).

## Why This Matters

- Clicking Analyze on an Archive card opens the analysis board on the position after the move, so the
  card and what it opens disagree, the case Phase 277 fixed for the Flaws tab.
- The card hid the best move on purpose, for a Retry button (SEED-261106-q92). The owner closed that
  seed on 2026-11-20: mastered and parked puzzles never come back to be solved, so the hiding protects
  nothing, and a parked puzzle is exactly the position the user kept missing.

## What Was Established

All 2026-12-08, from the code and prod.

- Phase 277 kept the Train cards pre-move with "Train puzzle cards keep the position before the flaw:
  that is the puzzle". That holds for the solve screen and the "Flaw fixed" banner (both show the
  puzzle itself), not for the Archive, which is a list of finished puzzles.
- The Archive replays the full PGN (`replay_at_ply`, `app/services/train_pool.py`), so the post-move
  board comes from pushing the played move: no castling or en-passant reconstruction is needed.
- The Flaw card's pre-move fallback (no SAN stored) is reachable but tiny: 66 of 8,384,483 prod
  `game_flaws` rows have no `move_san` at their ply.
- `MOVE_HIGHLIGHT_SEVERITY` is copied in four files (`FlawCard`, `LibraryGameCard`, `useGameOverlay`,
  `useLiveMoveFlaw`); Phase 277 deferred one shared map.

## Settled Decisions

Owner, 2026-12-08: option B (full parity: post-move board, tint, badge, green and blue arrows with
depth numbers), not A (board and tint only). "Implement it on a worktree and merge to main when done."
The phase's `CONTEXT.md` numbers the decisions and the defaults settled by Claude.

## Related

- Phase 277 (`.planning/phases/277-flaw-card-post-move-board/`), SEED-261206-p4f.
- SEED-261106-q92 (Retry from the Archive, closed 2026-11-20), SEED-261106-gw8 (the Archive tab).
- `frontend/src/components/train/TrainPuzzleCard.tsx`, `frontend/src/components/library/FlawCard.tsx`,
  `app/repositories/train_repository.py` (`get_archive_page`).
