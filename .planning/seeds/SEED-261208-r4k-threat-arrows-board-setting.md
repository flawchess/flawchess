---
id: SEED-261208-r4k
status: dormant
promoted_to: Phase 273 (stage 1 only, shipped; admins only since Phase 282 D-50)
planted: 2026-12-08
planted_during: explore session on branch phase/273-threat-check-mvp (Threat Check owner UAT)
trigger_when: stage 1 is done. Stage 2 when Threat Check's grader rules freeze and the arrows are wanted for everyone. It brings the TypeScript port itself: the routine game (SEED-261204-eji) grades on the server since 2026-12-24
scope: stage 1 small (one beta endpoint around the existing grader, one Board setting, one arrow layer on the analysis page). Stage 2 medium to large (TypeScript port of the grader core and the material search, a second browser Stockfish on the position after the pass); its unknown is whether the material search fits a browser budget
---

# SEED-261208-r4k: Threat arrows on the analysis board, our threat model, switched on in Settings > Board

A Board setting (default off) that draws red arrows on the analysis board for the moves the Threat Check
grader calls threats: what the side that just moved would play if the side to move passed. lichess
("show threat") and chess.com both have such a feature; ours draws Threat Check's own definition (D-55 and its
amendments), not a raw engine line. It is worth having twice over: as a debugging view of the threat model
on any position, and later as a user-facing feature.

**Promoted** 2026-12-08 into Phase 273 (owner: "implement it in this phase"), as decision D-68 and AC-15 in
`.planning/phases/273-threat-check-mvp/CONTEXT.md`. Stage 2 stays open here.

## What Was Established

Looked up 2026-12-08 in the code and Phase 273's CONTEXT:

- No seed or phase covered this. Phase 273 compared with lichess's "show threat" only for the definition
  (D-48: a null-move search drawing the best line, no threshold, no "no threat"; nothing to take over).
- The grader per position: one Stockfish search of the position for the player's ES, one MultiPV 4 search
  at 400k nodes on the position after the pass (about 0.8 s each on the dev box), and the pure-Python
  material search (median about 0.7 s, node cap 300k). `threat_search.grade_question` runs it for the drill.
- **No stored analysis can be reused.** The position after a pass never occurs in a game, and the full-game
  pass is MultiPV 1 anyway (MultiPV 2 only at flaw plies and tier-4b runner-ups, all on game positions).
  Moving the grader to MultiPV 2 would not save time at a fixed node budget (it buys deeper lines) and would
  change the engine test, which compares with the fourth-best line. Not pursued.
- Settings > Board holds two analysis-board arrow switches (next move, best move), stored in localStorage via
  `engineSettings.ts` (`BoardArrowId`) and part of Reset. Red is unused on the analysis board; the Threat
  Check key arrow is `MOVE_QUALITY_BLUNDER` (`THREAT_CHECK_ARROW_KEY`).
- The TypeScript port of the grader core is deferred to SEED-261204-eji (Phase 273 Deferred).

## The Idea

Two stages (owner agreed, 2026-12-08):

1. **Server-side, beta only (now).** A beta endpoint runs the exact drill grader on the analysis-board
   position; a Board setting, shown to beta users only, draws its threats. About 2.3 s of prod CPU per new
   position, acceptable for beta and exactly the code that grades the drill, which is what debugging needs.
2. **In the browser, for everyone (later).** Once the rules freeze, port the core and the material search to
   TypeScript (the committed fixture of D-14 keeps the port honest), run the engine test on a second browser
   Stockfish, open the setting to all users and drop the endpoint.

Set aside:

- **Port to TypeScript now.** The rules still change (D-67 landed 2026-12-07, owner UAT ongoing); every rule
  change would be made twice, and the overlay would debug the port, not the drill's grader.
- **A lichess clone** (browser Stockfish on the position after the pass, draw its best move): cheap, but it
  shows lichess's model, not ours, so it serves neither goal.
- **A readout next to the arrows** (which test fired, what it wins, unclear lines): owner, 2026-12-08, "Just
  showing the arrow is sufficient".

## Settled Decisions

Owner, 2026-12-08 (answers to D1 to D6; "create the seed, and implement it in this phase"):

- **D1 Beta only.** The row shows only to beta users (hidden, not disabled) and the endpoint refuses others
  (`current_beta_user`). Stage 2 lifts both.
- **D2 Analysis page only**, game replay and free variations alike. Never in Train drills or their solution
  screens (they would give the answer away; the solution already shows the key), bot games or Openings.
- **D3 The arrows follow the board**: always what the side that just moved threatens if the side to move
  passes, so the side flips every ply, as on lichess.
- **D4 Every position is graded**, not only the drill's undecided band (D-56): a hanging piece in a won
  position is shown. Known cost: outside the band the engine test is nearly blind, so the material test
  carries the overlay there. In check: no arrows (the pass is illegal).
- **D5 Arrows only, no loading cue.** For about 2 s after landing on a position, "no arrows" can mean "no
  threat" or "still computing". A one-line status can be added if that gets in the way.
- **D6 Built inside Phase 273** (owner overrode the recommendation of a separate phase after 273 merges).

Defaults settled by Claude (overridable):

- The endpoint takes only the FEN and runs both searches (no stored-eval lookup): parity with the drill at
  the cost of one extra search.
- Only the "threat" verdict draws arrows; unclear lines, riders (D-62) and delays (D-67) do not. All key
  moves are red (`MOVE_QUALITY_BLUNDER`) and solid. (First built with the heaviest solid and the rest
  translucent; changed after owner UAT the same day, because equal wins were ranked by Stockfish's
  MultiPV order: Nxd4 drawn heavier than exd4, both winning the same pawn. See D-68 in Phase 273.)
- A material search that hits its node cap still shows the threats it found (the drill skips such a
  question; for a display, a partial key is better than none).
- A request goes out once the board has rested on a position for about 400 ms; a result is only drawn on the
  position it was computed for. Results are cached per position (FEN without the move clocks) in the
  browser (TanStack Query) and in an in-process LRU on the server, cleared by a deploy. An engine failure
  draws nothing.
- Off by default, part of Reset, the same Umami events as the other two arrow rows. Label "Threat arrows",
  description "Red arrows on the analysis board for what the side that just moved threatens if the other
  side passes." Copy goes through the owner's spot-check.

## Open Questions

- Stage 2: does the material search fit a browser budget in TypeScript (Python: 0.7 s median, 300k-node cap)?
  Answered by timing the port on the calibration recordings.

## Related

- Phase 273 (`.planning/phases/273-threat-check-mvp/`), its grader: `app/services/threat_grader.py`,
  `threat_material.py`, `threat_search.py`.
- SEED-261204-z0n (Threat Check), SEED-261204-eji (routine game, the TypeScript port).
- `frontend/src/components/settings/SettingsPanel.tsx`, `frontend/src/lib/engineSettings.ts`,
  `frontend/src/hooks/analysis/useAnalysisBoardArrows.ts`.
