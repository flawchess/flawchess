---
id: SEED-261209-7ag
status: dormant
planted: 2026-12-09
planted_during: explore session during Phase 273 (Threat Check MVP), from the owner noticing that the train avatars name a tactic ("allowed fork in 2") the board does not show
trigger_when: owner picks it up after Phase 273 has merged (deferred by the owner on 2026-12-09); no dependency beyond that
scope: one small-to-medium phase. Backend - the three train solution payloads carry the stored tactic lines (no migration, the data exists and `fetch_tactic_lines` already reads it). Frontend - a shared countdown overlay for the three solution boards, reusing the analysis board's arrow and check-mark builders. Sizing unknown - how often the live stepped line leaves the stored line (decides how often the countdown is cut short).
---

# SEED-261209-7ag: Train solution boards count down the tactic depth, like the analysis board

On the three train solution screens (puzzle reveal, Blunder Check solution, Threat Check
solution) the avatar already names the blunder's tactic with its depth, the same text as the
analysis board's move info strip ("allowed fork in 2"). The board shows nothing of it. This seed
puts the depth number on the board: on the line's first arrow at the start position, then as a
countdown N ... 2, 1, check mark while the user steps through the line, as the analysis board
does in game mode.

## Why This Matters

The avatar says "fork in 2" and the user has to find the two moves on their own. Every other
surface that names a tactic also draws its depth on the board (analysis board countdown since
SEED-065, Flaw card since Phase 277, Train Archive card since Phase 279). The train solutions are
the place where a user most wants to see how the tactic plays out, and the one place without the
number.

## What Was Established (2026-12-09, code read on `phase/273-threat-check-mvp`)

- **The tags are already on all three screens.** The puzzle reveal (`PuzzleRevealResponse.flaw`,
  `GameMoveFlaw`), the Blunder Check solution and the Threat Check solution (`game_flaw`) each
  carry `allowed_tactic` / `missed_tactic` as `TacticSlot {motif, depth}`, server-gated. The avatar
  text is `gameBlunderParts` (`frontend/src/lib/gameBlunderSentence.ts`); it hides a non-mate
  tactic deeper than `MAX_COMMENTED_TACTIC_DEPTH = 5` (display depth).
- **The stored tactic line is not in any train payload.** The depth counts along the stored engine
  PV the tagger saw (`game_positions[ply].pv` for missed, `game_positions[ply+1].pv` for allowed).
  `TacticLinesResponse` / `library_repository.fetch_tactic_lines` (`app/schemas/library.py`,
  `GET /library/flaws/{game_id}/{ply}/tactic-lines`, logged-in, not owner-scoped) already serves
  both lines to the analysis board.
- **The stepped lines on the train boards are live-engine lines, not the stored line.** The
  reveal's best line is the key move plus the live search; its game line is the game move plus the
  game-move search (`lib/trainRevealLines.ts`). Threat Check's game line is only
  `[played_uci, refutation_uci]` (`lib/threatCheckSolution.ts` `gameLine`). So a countdown can
  follow the shown line only while that line equals the stored one.
- **The analysis board already solves this.** `hooks/analysis/useAnalysisBoardArrows.ts` draws the
  countdown only while the board is on the stored line (`contextualOnStoredLine`), with
  `buildPvArrow` (number on the next stored move, payoff colour after depth 1) and
  `buildTacticResolvedMarker` (check mark on the punchline square), and `tacticLineLands` keeps a
  truncated mate from getting a check. Off the stored line it stops.
- **Depth scale (Phase 277):** one scale everywhere; display depth = stored 0-based depth + 1,
  counted from the first move of its own line. The allowed line starts with the opponent's reply,
  one ply after the flawed move.

## The Idea

Owner's choice 2026-12-09: the full countdown, not just one number on the first arrow.

- **At the start position:** the missed depth on the best-move arrow; the allowed depth (see D1).
- **While stepping a line** whose moves so far equal the stored line: the next move's arrow
  carries the remaining depth, the punchline is "1", the position after it gets the check mark,
  later moves draw in the payoff colour. The moment the shown line leaves the stored one, the
  countdown stops (no number, no check), the same rule as the analysis board.
- **Which line counts which tactic:** the missed tactic counts along the best (key) line, the
  allowed tactic along the game line from the reply on.

Set aside: **one number on the first arrow only** (Flaw card style). Cheaper (frontend only), but
the owner wants the line to show where the tactic lands.

## Suggested Decisions (Claude's recommendations, not yet confirmed; the owner deferred the discuss step)

- **D1 - The allowed number at the start position.** The owner wants numbers both at the start
  and while stepping. At the start the board shows the game move, not the reply. Options: (a) no
  allowed number until the user steps the game move, the reply arrow then carries it; (b) put the
  allowed number on the game-move arrow, which breaks the Phase 277 one-scale rule (it would have
  to read depth + 1 or mean something else); (c) draw the stored reply as an extra arrow at the
  start position, from a square the moving piece has not reached yet. Recommendation: (a), the
  only one that keeps the scale and the board honest; the avatar text already names the tactic
  at the start.
- **D2 - How the stored line reaches the screens.** Embed the stored lines (UCI) in the three
  solution payloads, built with `fetch_tactic_lines`, versus calling the tactic-lines endpoint
  from the train screens. Recommendation: embed; the solution request already resolves the flaw,
  herrings and foreign blunders are another user's game (the endpoint is not owner-scoped so it
  would work, but it is one more round-trip and one more loading state on a reveal).
- **D3 - The depth cut.** Draw the countdown only when the avatar names the tactic (same gate,
  `MAX_COMMENTED_TACTIC_DEPTH`, mates exempt), so board and text never disagree.
  Recommendation: yes; overridable.
- **D4 - Colours.** Use the analysis-board line colours (missed green, allowed Stockfish blue,
  their payoff variants) and keep each screen's existing arrow for the chip itself.
  Recommendation: reuse `buildPvArrow`'s palette; settle in UAT against Threat Check's own red
  threat arrows.

## Open Questions

- How often does the live stepped line leave the stored line in the first moves? If the live
  reply often differs from the stored one, the allowed countdown rarely shows. Answer: sample a
  few dozen reveal solutions in the running app (or compare stored `best_move` with the server's
  `key_uci` / `refutation_uci` in the DB) before planning.
- Threat Check: does the threat line itself (the opponent's null-move threat) ever get a depth?
  It has no stored tag, so presumably not; only the anchor question's game line counts down.

## Related

- SEED-065 (closed): the analysis board's tactic line countdown.
- SEED-261206-p4f (closed, Phase 277): one depth scale; Flaw card depth numbers.
- SEED-261208-t5w (closed, Phase 279): Train Archive card depth numbers.
- SEED-261204-z0n: Threat Check training (Phase 273).
- `frontend/src/lib/tacticArrows.ts`, `frontend/src/hooks/analysis/useAnalysisBoardArrows.ts`,
  `frontend/src/components/train/TrainReveal.tsx`,
  `frontend/src/components/train/blunder-check/BlunderCheckSolution.tsx`,
  `frontend/src/components/train/threat-check/ThreatCheckSolution.tsx`.
