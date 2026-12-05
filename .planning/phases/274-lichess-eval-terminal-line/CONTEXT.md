# Phase 274: refutation line for last-move flaws of lichess-eval games (SEED-261205-t3l)

Incident #23 in `.planning/DATA-GAPS.md`. Promoted 2026-12-05.

## Problem

A flaw on a lichess-eval game's last move gets no refutation line. The line after the flaw
starts at the final position (row `ply_count`, no move), and only the engine result of that
position supplies its pv (`_write_flaw_pvs`). The lease, the submit and the local drain
pass `include_terminal=not is_lichess_eval_game`, so the final position of a lichess-eval
game is never searched. Tier 4 then finds no pv at node 0 and writes `[]` for good.

Measured 2026-12-05 on prod (last-move flaws, final board not checked for game-over):
lichess-eval 6,553, of them 6,251 `[]` and 301 NULL; 5,446 have no pv on the final row.
Repair census (completed non-guest games, final row without a pv): 5,145 games, 532 of them
with a game-over final board (525 stalemates) whose `[]` is correct; 4,613 searches.
Benchmark: not affected. Its lichess arm runs homogenized (`is_lichess_eval_game` False),
so it already leases the terminal: 772 `[]` of 37,573, 32,628 NULL waiting for tier 4.

## Decisions

- **D-1 Lease the terminal for every game.** The lease, the submit and the local drain
  collect the terminal target for lichess-eval games too (`include_terminal=True` in all
  three; the tier-4b best-move lanes keep `False`, they write no pv). The terminal is used
  for its pv only. The write path already skips terminal targets for lichess-eval games
  (no eval write, no best move on the final row), so the lichess `%eval` of the last move
  and canary i's "impossible rows" stay untouched. Seed Q2: always leased, not only when
  the last move is a flaw candidate (flaws are classified at submit; one extra search per
  game).
- **D-2 A terminal without a pv is a hole for a lichess-eval game (seed Q1).** Counted in
  `failed_ply_count`, so Path B retries the game and Path C stamps it at the attempt cap.
  Counted whether or not the last move is a flaw: the hole count runs before the
  classification, engine games already count a failed terminal search, and a one-search
  retry is cheap. Not added to `_count_prior_holes`: a round whose only failure is the
  terminal is charged an attempt once nothing else progressed, which keeps the loop
  bounded. Accepted: a re-lease whose terminal search fails again after an earlier round
  stored the final pv costs one extra round (no stored-pv exception, unlike
  `_is_lichess_best_move_hole`; re-leases of lichess-eval games are rare).
- **D-3 Benchmark: no search repair (seed Q3).** Measured above. The relink pass of D-7
  does run there (it searches nothing); the script refuses the search pass on `--db
  benchmark`, since homogenized games carry `lichess_evals_at`.
- **D-4 Backlog through a new script, `scripts/repair_terminal_lines.py`,** not a mode of
  `scripts/repair_lease_skips.py` as the seed suggested. That script's prod run (#20) is
  paused on the Windows box and resumes from its frozen work list and cursor with whatever
  code the box pulls, so a new mode would put changed code in the path of a multi-day run.
  It would also share little: its scope (engine games since 2026-07-03) is part of the work
  list, every read and the fingerprint under the lock; its node-0 pass excludes the final
  row (`move_san IS NOT NULL`) and pins each search to the stored best move, which the final
  row does not have. The new script reuses its helpers (engine pool, PGN replay, advisory
  lock, the `[]`-NULLing SQL, `_refresh_blobs_completed`). Owner offered integration on
  2026-12-05 after the pause; kept separate for these reasons.
- **D-5 Backlog scope and write.** Non-guest lichess-eval games with a flaw whose allowed
  line starts at the final row (`move_san IS NULL`), that line NULL or `[]`, and no pv on
  the final row. The final board is replayed from the PGN; a game-over board is skipped.
  Unpinned search at the live budget (the final row has no best move to pin). Under the
  per-game advisory lock, in one transaction: write the pv on the final row only where it
  is still empty, NULL the `[]` allowed lines whose node 0 now has a pv, refresh
  `blobs_completed_at`. Nothing else is written: no eval, no best move, no flaw change.
  Tier 4 rebuilds the NULL lines and re-derives their tactic tags in the same write
  (`apply_flaw_blob_results`), so no separate retag run is needed, once D-7 is deployed.
  The final row is the row without a move that has no row after it (a mid-game row whose
  SAN failed at import has no move either).
- **D-7 Tier 4 builds lines from the final row (review finding 1, incident #24).** The
  independent review found that `_replay_board_at_ply`, tier 4's board map, stored the
  board before each move only, so the final position was missing. Every NULL allowed line
  of a last-move flaw became a `[]` sentinel, whatever pv the final row held: engine games
  and lichess-eval games alike, and the D-5 repair would have been undone by the next
  tier-4 pick. Fixed in this phase (the final board is added to the map), since the
  phase's goal is unreachable without it. It is a separate incident, #24 in DATA-GAPS:
  it explains the engine-game class deferred in the first CONTEXT draft (28,410 `[]` lines
  with a final-row pv). Repair: a second pass of the same script, `--pass relink`, NULLs
  a `[]` allowed line whose final-row pv walks at least one legal move (no search, no
  other write; a game-over final board is skipped), then tier 4 rebuilds it. The search
  pass is `--pass search`.
- **D-8 A terminal pv of `""` is a hole** (review, minor): `_is_lichess_terminal_hole`
  tests for a falsy pv, matching the derivation's `not pv`.
- **D-6 Consistency of the lichess eval and our line (seed Q4).** Not a blocker: the flaw
  stays classified from the lichess eval, the line illustrates it. Part of the owner
  spot-check after the repair.

## Deferred

- (Moved into scope by D-7: the engine-game last-move `[]` lines with a final-row pv,
  28,410 on prod, and the 1,100-odd lichess-eval ones. Cause found by the review.)
- Review finding 2 (pre-existing, every ply): on lichess-eval games the stored flaws come
  from the lichess evals, while the worker's hint and the submit's derivation use our
  Stockfish evals. A flaw Stockfish does not see gets no tokens and waits for tier 4 (now
  fine for the last move, D-7); a sentineled line in the same submit is rewritten only by
  a later blobbing round. Not a regression of this phase, not repaired here.
- The canary i threshold reset stays with Phase 272 AC-12.

## Acceptance criteria

1. The atomic lease of a lichess-eval game whose final board is not game-over includes one
   terminal position. Test.
2. A lichess-eval game whose final board is game-over gets no terminal target. Test.
3. An atomic submit for a lichess-eval game whose last move is a flaw writes the final
   row's pv; the final row's eval and best move stay NULL and every stored lichess eval is
   unchanged. Test.
4. An atomic submit for a lichess-eval game without a terminal result counts one hole
   and the game stays pending; a later round failing only on the terminal is charged an
   attempt; with the terminal, the game completes. Test.
5. The local drain tick writes the final row's pv for a lichess-eval game the same way.
   Test.
6. The repair script writes the final-row pv, NULLs the `[]` allowed line, refreshes
   `blobs_completed_at`, and writes nothing else; it skips an engine game, a game-over
   final board, and a game whose final row got a pv between read and write. Tests.
7. A dry run of the repair script against prod reports the work list and the searches
   without writing. Command and output in SUMMARY.
8. Full pre-merge gate green; independent review done.
9. After the deploy and the repair run (owner deploys, operator runs): last-move
   lichess-eval flaws with `[]` and no final-row pv read 0 apart from failed searches;
   after the relink pass, last-move `[]` lines with a walkable final-row pv read 0; the
   canary i lines drop. Post-merge, in `UAT.md`.
10. Tier 4 leases the allowed line of a last-move flaw from the final row's pv and writes a
    non-empty line (D-7), both after a live submit and after the search pass. Tests,
    proven by reverting the replay fix.
11. The relink pass NULLs a `[]` line with a walkable final-row pv and writes no row;
    it skips an unwalkable pv, a game-over board and, as a dry run, writes nothing; a
    mid-game row without a move is not taken for the final row; the search pass is
    refused on the benchmark. Tests.
