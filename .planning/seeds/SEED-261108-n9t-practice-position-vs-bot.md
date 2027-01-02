---
id: SEED-261108-n9t
status: promoted
planted: 2026-11-08
planted_during: v2.27, phase 246 (training-features research session); reworked 2027-01-02 in an explore session
trigger_when: ready for promotion (decisions settled 2027-01-02)
scope: one large phase in three parts (move numbering and repair, statistics filter, the feature). The move numbering is not sized yet and may be the largest part
absorbs: SEED-149 (the statistics filter is built in this phase, owner 2027-01-02)
supersedes: narrows SEED-184 to a first step (SEED-184 stays the scheduled, graded version)
---

# SEED-261108-n9t: Play a bot from any position on the analysis board

Promoted: 2027-01-02 to Phase 293 (`phases/293-play-from-here/`, branch `phase/293-play-from-here`). Decisions are
numbered anew there (D-01 to D-17, AC-1 to AC-16).

"Play from here" on the analysis board: the user picks any bot and plays on from the position on the board, as
with lichess's "Continue from here". The game lands in the Library and counts in no statistics.

## Why This Matters

- Users have asked for it repeatedly (owner, 2027-01-02).
- What they want is to try a position out ("could I have won this?"). Train drills single critical moves; playing
  a position out trains technique over many moves, against a bot that plays like a human.
- It reuses what exists: the 36 bots, the bot game, the Library and the analysis board.

## What Was Established (2027-01-02)

From the code, prod and Umami.

- **Reach:** in 28 days `/analysis` had 743 sessions, `/bots` 385. 83 players finished 539 bot games (Sparring
  included).
- **The engine is ready.** `selectBotMove` works from a FEN. The game loop around it assumes the standard start:
  `useBotGame` (`new Chess()`, `replayToPly`, `activeColor` from ply parity), `newGameSnapshot`, `MoveListPanel`
  (numbering by index).
- **Saving and resuming works by PGN.** chess.js 1.4 keeps `[SetUp]`/`[FEN]`, clocks and move numbers through
  `pgn()` and `loadPgn()` (tried with a Black-to-move endgame, and with no move played). `restoreChess` needs no change.
- **Backend:** `normalize_flawchess_game_or_reason` handles the clock check for a Black-to-move start, but writes
  `initial_fen=None` (`app/services/normalization.py:747`).
- **Bots resign early from a won start.** The rule is fullmove 20 or later plus 3 to 5 lost turns in a row
  (Grinders 10), and a FEN carries its move number. From a won endgame the bot gives up after a few moves.
- **Bot stars:** `count_wins_by_persona` has no start-position check. Sparring's rating estimate
  (`recent_bot_results`) already leaves custom starts out.
- **Statistics:** SEED-149 was never built. 1,763 custom-start games of 111 users (522 in August), all chess.com;
  5 Train puzzles come from them.
- **Black-to-move starts are numbered wrongly** (`DATA-GAPS.md` #35). `process_game_pgn` numbers plies from 0
  whatever the side to move, and all readers treat even plies as White's. So the mistakes are not found: of games
  with at least 20 plies, 22 of 438 Black-to-move starts have flaws, against 802 of 868 White-to-move starts.
  Many "Play from here" games would start with Black to move.

## The Idea

"Play from here" opens the normal bot roster with a small board that shows the start position. The user picks bot,
color and time control as usual and plays. "Analyze" works as today, and Rematch starts from the same position.

Set aside:
- **Playing on the analysis board itself:** the page runs its own engines, and the eval bar, arrows and lines would
  have to be hidden.
- **Carrying the moves before the position into the new game:** the original moves would count twice, in the
  openings and in the flaws.
- **Not saving the game:** reviewing it is half the value.
- **Practising one position repeatedly, with goals or a schedule:** stays in SEED-184.

## Settled Decisions (owner, 2027-01-02)

- **Use case:** try a position once, plus Rematch from the same position.
- **Library:** the games are saved, and left out of all statistics.
- **D1 Entry:** an item in the analysis board's More menu, in every layout. The control row is tight on phones. The
  "Moves that Cost You" cards come later (this reverses the order of 2026-11-08).
- **D2 Color:** preselected is the side at the bottom of the board, which in the user's own games is the color they
  played. It can be changed.
- **D3 Resigning:** "Bot may resign" starts off for these games, so a won position can be played to the end. The
  player can switch it on.
- **D4 Statistics filter: part of this phase.** Recommended was a separate step before it; the owner wants it built
  here. Scope as in SEED-149: the default in `apply_game_filters`, Library opt-in, Train pool.
- **D5 Black-to-move starts:** fix the numbering at the source and repair the 592 games already stored. In this phase
  too, since it was tied to D4.

Defaults (Claude, overridable):
- All 36 bots, custom bots and the usual time controls. Full clocks for both sides.
- The opening book is off: it matches the moves from move 1, and an empty history would match the wrong lines.
- A win from a chosen position earns no bot star.
- An unfinished bot game is offered first (resume or discard). After a discard the position is still there.
- The menu item is disabled when the game on the board is over, and for positions the engine cannot play.
- Library cards show a small "From position" label.
- Draw offers work as in any bot game.
- No Sparring from a position.
- A `trackFeature` event for the menu item.

## Suggested Order (Claude)

1. Move numbering, with the repair script and a prod dry run.
2. Statistics filter (SEED-149).
3. The feature. It must not ship before 1 and 2, since its games would be stored wrong and counted.

## Open Questions

- **How to number a Black-to-move start.** The likely fix gives its first move ply 1. What reads ply 0 or equates
  ply and list index has to be listed first: `ply_count`, the eval queue, lease and submit, `game_flaws`,
  `game_best_moves`, the analysis board's main line and eval chart. The alternative, a start color that every
  reader looks up, touches more places. Settle it in the phase's `CONTEXT.md`.
- **Repair:** shifting the plies is not enough, since the flaws were never found. The games need
  re-classification, and possibly new engine lines.

## Related

- SEED-149: the statistics filter, built in this phase.
- SEED-184: the scheduled, graded version (convert or defend own positions).
- `DATA-GAPS.md` #35: Black-to-move starts.
- Frontend: `components/analysis/AnalysisMoreMenu.tsx`, `pages/Bots.tsx`, `hooks/useBotGame*.ts`,
  `lib/botGameSnapshot.ts`, `lib/botDrawGate.ts`, `components/bots/PersonaDetailSurface.tsx`, `SetupScreen.tsx`
- Backend: `services/normalization.py`, `services/store_bot_game_service.py`, `services/zobrist.py`,
  `repositories/query_utils.py`, `repositories/game_repository.py`
