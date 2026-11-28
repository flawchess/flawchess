# Phase 266: Facepalm score for sideline blunders on the analysis board (SEED-261128-lf7)

Promoted 2026-11-28 from `.planning/seeds/closed/SEED-261128-lf7-live-facepalm-score-on-analysis-sidelines.md`.
The seed holds the motivation and the rejected alternatives; this file holds what is locked.

## Goal

A move the user tries in an Analysis sideline that grades as a live blunder gets a facepalm score
and type, shown in the move info strip, the move list and on the board exactly like a stored
main-line blunder.

## Locked decisions

Owner, 2026-11-28:

- **D-01** Analysis board only. The Train solution screen is out.
- **D-02** The score is computed by a stateless backend endpoint, not by a TypeScript port.
- **D-03** A live blunder at or above the facepalm cut turns `??` into `???` on the board and in
  the move list, not only in the strip.
- **D-04** No tactic tags on live blunders.

Settled here, each with its reason:

- **D-05 Endpoint: `POST /library/facepalm-score`**, authenticated like its neighbours, no DB
  access. Request: the pre-blunder FEN, the played move (UCI), the best line and the refutation
  line (space-joined UCI, the stored-line convention) and the three Maia probabilities. Response:
  `facepalm_score` and `facepalm_type`, both null when the row is not scorable. It calls
  `facepalm_material_inputs` and `facepalm_score` with `FACEPALM_LIBRARY_LAMBDA`, the lambda of the
  Analysis page's stored markers, so a sideline and a main-line blunder are on one scale. The type
  is nulled whenever the score is null (the readers' rule).
- **D-06 Inputs come from data the board already has; no extra search.** Best line: rank-1 PV of
  the parent position, cached per FEN next to its eval. Refutation line: rank-1 PV of the shown
  position once its search is complete. Maia: played and best move from the parent's cached curve,
  the reply from the shown position's curve, all three at the mover's pinned rating rung
  (`pinnedEloForMover`, the gem path's helper). The reply is read at the blunderer's rating, as on
  the server.
- **D-07 Only live blunders are scored**, one request per node, first result wins and is kept per
  node (like `liveFlawByNode`). Mistakes and stored main-line moves never call the endpoint.
- **D-08 Maia off means no score.** With the Maia card switched off the blunder stays a plain
  `??`, as gems stay undetected. No fallback model.
- **D-09 The strip keeps its game-mode gate.** Free play has no strip today; a free-play blunder
  still gets the `???` glyph and the move-list popover. "By opponent" follows the gem rule: in game
  mode, the mover is not the user's color.
- **D-10 A failed request leaves the blunder unscored** and is not retried for that node. The
  error is captured once (manual call outside TanStack Query, `frontend/CLAUDE.md`).

Added during the build:

- **D-11 The strip names what the blunder loses or misses** (owner, 2026-11-28): the avatar's
  four-way type line in the avatar's own words (`gameBlunderSentence`'s copy table: "loses
  material", "allows checkmate", "missed a chance to win material", "missed checkmate"), before the
  score, which then starts its own sentence: "Qd2 ???: loses material. Facepalm score 99%". The
  endpoint returns `type_line`, derived exactly as for a stored blunder in the puzzle reveal
  (`type_line_facts` + `type_line_of`); below the minimum swing it is null and the strip shows the
  score alone. Sideline blunders only: stored main-line markers carry no type line.
- **D-12 Review fix: the lines are the FINISHED search's.** The engine commits eval and lines from
  the first info line, so gating on a non-null eval sent one-move lines (score null and stuck, or a
  missed win read as zero). `completedPv` now requires `!isAnalyzing`, and only final lines are
  cached as a parent's best line.
- **D-13 Review fix: answers are keyed by (parent FEN, move, pinned rating), not by node id.**
  `loadMainLine` restarts node ids at 0, so an id-keyed cache handed one tree's score to another
  tree's move after a paste or game switch. The per-node map is derived from the current tree each
  render; nothing is reset on Reset, and a replayed move reuses its score without a request.

- **D-14 Game moves get the type part too** (owner, 2026-11-28): a stored main-line blunder whose
  strip shows its score (no tactic tag) reads like a sideline one: "Nxe5 ??: loses material.
  Facepalm score 64%". With a tactic tag the strip keeps showing the tag only (no room next to the
  Best / Punish buttons, and the tag already says what happened). Open, to settle with the owner
  at the start of the next session: where the type line comes from (settled in D-17). The owner suggested reusing the two-way type the badge popover already has; measured
  on prod that mislabels a large share of blunders, so Claude recommends the puzzle reveal's
  `stored_type_line`.
- **D-15 The facepalm popover is congruent with the strip** (owner, 2026-11-28): its type line
  uses the same four-way wording as the strip and the avatar, and is left out when the strip names
  no type. Today `FACEPALM_TYPE_SENTENCE.missed_win` ("the best move won material or led to
  checkmate") is false for missed wins with no material and no mate: 0.4% of them at 70%+, 9% at
  50-69%, 36% below 50% (prod, 2026-11-28). Surfaces: analysis move list, strip badge, Library
  Flaws cards, eval chart tooltip, avatar badge. The stats and benchmark zones keep the two-way
  type. Open: the rule's source, which now has to be cheap on list surfaces (settled in D-17).
- **D-16 One phase, one merge** (owner, 2026-11-28): the sideline half is not merged on its own.
  Sideline scores, the game-move type part (D-14) and the popover change (D-15) land together, so
  the wording changes on every surface at once.
- **D-17 The type line comes from the puzzle reveal's exact rule on every surface** (settles the
  open point of D-14 and D-15, 2026-11-28). `stored_type_lines` replays a game's PGN once and
  gives every scored blunder what `stored_type_line` gives it. Game-card markers (single game and
  Library list) and Flaws list items carry `type_line`. No migration, no change to the approved
  rule. The cheaper rule on the stored `material_loss` / `material_missed` means (handover option
  B) was measured on 2,000 scored prod blunders: it disagrees on 20.9% (419), mostly by dropping
  "loses material" (226) or the missed-material line (149) where the settled swing is 2 or more;
  mates agree on all 144. No threshold repairs it (21.3% at 1.5, 25.4% at 1.0). The exact rule
  costs 1.8 ms per blunder with a replay each, less with one replay per game. Script and data:
  `temp/uat266/compare_type_line_rules.py`, `type_line_rule_compare.json` (gitignored).
- **D-18 Strip layout and wording** (owner, 2026-11-28). With a type part the score sits in
  parentheses after the badge: "Qc5 ??? (92%): loses material". "… loses material. Facepalm score
  92%" fitted, but the missed-material wording needed three lines next to Best / Punish and the
  clamp cut the score off (18% of the strip's scored, untagged blunders are missed-material). A
  scored blunder without a type line keeps "Rf7 ??: Facepalm score 50%". This replaces the
  sentence form of D-11 and D-14 for sideline and game moves alike.
- **D-19 "missed a material win"** replaces "missed a chance to win material" on every surface,
  the avatar included (owner, 2026-11-28): the long phrase still clipped at 375 px with the score
  in parentheses. One copy table, `TYPE_PART_COPY` in `frontend/src/lib/facepalm.ts`.
- **D-20 Popover type line** (owner, 2026-11-28): a plain sentence in the strip's words ("Loses
  material.", "Allows checkmate.", "Missed a material win.", "Missed checkmate."), left out
  without a type line. The trigger's accessible name ends with the same words. The two-way labels
  `FACEPALM_TYPE_LABEL` / `FACEPALM_TYPE_SENTENCE` are gone; the two-way type stays a stats
  dimension and the popover gate (score and type travel together).

## Deferred

- Tactic tags on live blunders (see the seed).
- The Train solution screen.

## Acceptance criteria

- **AC-1** The endpoint returns the same score and type as `facepalm_score` /
  `facepalm_type_of` over `facepalm_material_inputs` for the same inputs. Test:
  `tests/routers/test_library_facepalm_score.py`.
- **AC-2** A missing or too-short line, or an illegal played move, gives a 200 with both fields
  null; an invalid FEN or an out-of-range probability gives 422; no auth gives 401. Same test file.
- **AC-3** A sideline node with a live facepalm entry gets `facepalmScore` / `facepalmType` in the
  move-list marker map, and the strip shows the flaw headline ("Facepalm score N%") off the main
  line. Tests: `useAnalysisGemMarkers` and `moveInfo` unit tests.
- **AC-4** The request is built only when every input is present, with the best line from the
  parent and the refutation line from the shown position. Test: `liveFacepalm` unit tests.
- **AC-6** The endpoint returns the avatar's type line (`allowed_material` for the label-35
  fixture, `missed_mate` for a quiet move that misses Qxh7#), and the strip renders "<move> ???:
  loses material. Facepalm score N%". Tests: `test_library_facepalm_score.py`,
  `ExplainBar.test.tsx`, `moveInfo.test.ts`; browser check as in AC-5.
- **AC-7** A stored main-line blunder without tactics shows the type part before its score in
  the strip, with the same wording the puzzle reveal gives the same blunder; with tactics the strip
  is unchanged. Tests: a backend test on the game card's flaw markers, `ExplainBar.test.tsx` /
  `explainBar` unit tests; browser check on game 3257944 (plies 45 and 58) at desktop and the
  375x647 phone size, nothing clipped by the strip's two-line clamp.
- **AC-8** Every surface that opens the facepalm popover names the same type line as the strip
  for the same blunder, and none when the strip names none. Tests: `FacepalmExplanation` unit
  test over the four lines and null; backend tests that each payload feeding a popover carries the
  type line; browser check on the move list, a Flaws card and the eval chart tooltip.
- **AC-5** Browser check on a real game: play a blunder in a sideline, see `??` become a scored
  badge with the strip line and the popover naming the type; a score at or above the cut shows
  `???` on the board and in the move list.
