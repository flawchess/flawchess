---
id: SEED-261128-lf7
status: promoted
planted: 2026-11-28
planted_during: explore session, no active phase
trigger_when: promoted the same day
scope: one small phase. One stateless backend endpoint over existing pure functions, plus frontend wiring on the Analysis page
promoted_to: Phase 266 (2026-11-28)
---

# SEED-261128-lf7: Facepalm score for blunders tried out in an Analysis sideline

When a user tries a move in a sideline on the analysis board and it is a blunder, the board says
"??" and nothing else. Stored main-line blunders say how obvious the blunder was (facepalm score)
and whether it allowed a loss or missed a win. The same feedback is wanted for sideline blunders.

Promoted to Phase 266 on 2026-11-28; decisions and acceptance criteria live in
`.planning/phases/266-live-facepalm-sidelines/CONTEXT.md`.

## What Was Established (2026-11-28, code read)

- Gems and great moves are computed live on the analysis board (`useAnalysisGemMarkers`, a second
  grading engine on the parent position). The Train solution screen deliberately has neither:
  `useTreeMoveGrading` never loads the ONNX runtime and labels such moves `best`.
- The live `??` comes from `useLiveMoveFlaw` (parent eval vs child eval).
- The facepalm score reads five scalars: Maia probability of the played move, of the best move and
  of the refuting reply, plus `material_loss` and `material_missed` from the quiet-point walk over
  the refutation line and the best line. On the board all raw inputs already exist: the parent's
  Maia curve is cached, the child's is computed for the shown position, the child's live PV is the
  refutation line and the parent's rank-1 PV is the best line. No extra search is needed; only the
  parent PV has to be cached (`engineEvalByFen` kept cp/mate only).
- The move info strip (`ExplainBar`) already renders a headline from `facepalmPct` and
  `facepalmBadge`, so the UI needs no new component.

## The Idea

Analysis board only. For a sideline move graded a live blunder, send the two PVs and the three
Maia probabilities to a stateless backend endpoint that reuses `facepalm_material_inputs` and
`facepalm_score`, and show the result in the strip, the move list and on the board like a stored
blunder.

Alternatives set aside:

- **TypeScript port of the material walk and the model** (no round trip). Rejected by the owner,
  2026-11-28: it would be a third copy of a model refit three times in November.
- **Train solution screen.** Excluded by the owner, 2026-11-28: it would load Maia into Train
  (download, iOS wasm reservation budget).
- **Allowed / missed tactic tags on the same endpoint.** Excluded by the owner, 2026-11-28. The
  detector is a pure function and would run on the same payload, but stored tags pass the
  forcing-line gate, which needs best and second-best evals at every solver node. The browser has
  those for the first node at most, so live tags would be ungated and over-tag. Worth a seed of its
  own if wanted later: ungated tags plus the already-winning reject and a first-node only-move
  check, judged by an owner spot-check.

## Known Limits

- Browser-depth PVs and the nearest Maia rating rung differ from the server's lines and exact
  rating, so a sideline score is not comparable to the last digit with a stored one.
- The model was fitted on blunders played in games; a sideline move played on purpose to see why it
  fails gets the same reading ("how obvious is the refutation at this level").
