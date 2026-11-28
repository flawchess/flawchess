# Phase 266 summary: facepalm score for sideline blunders on the analysis board

Built 2026-11-28 from SEED-261128-lf7 on `phase/266-live-facepalm-sidelines`. Squash-merged to `main` 2026-11-28.

## What shipped

- `POST /library/facepalm-score` (`app/routers/library.py`, schemas in `app/schemas/library.py`,
  logic in `app/services/facepalm_live.py`): stateless, authenticated, no DB. Takes the pre-move
  FEN, the move, the best line, the refutation line and three Maia probabilities; returns
  `facepalm_score`, `facepalm_type` and the avatar's `type_line`, computed by the same functions as
  a stored blunder (`facepalm_material_inputs`, `facepalm_score` with the library lambda,
  `type_line_facts` + `type_line_of`).
- `frontend/src/lib/liveFacepalm.ts`: builds the request from what the board already has (no extra
  search): the parent's final rank-1 line, the shown position's final line, the two Maia curves read
  at the mover's pinned rating rung.
- `frontend/src/hooks/analysis/useLiveFacepalm.ts`: one request per (parent FEN, move, rating),
  answers kept by that key and mapped onto the current tree each render; `withFacepalmMarker` turns
  the board's `??` into `???` at the 70% cut.
- Wiring: move-list markers carry score, type, mover and type line (`useAnalysisGemMarkers`), the
  strip shows "Qd2 ??? (99%): loses material" off the main line (`moveInfo.ts`, `ExplainBar.tsx`).
- Stored blunders name what they lose too (D-14, D-17): `stored_type_lines`
  (`app/services/blunder_check_feedback.py`) gives every scored blunder of a game its type line
  with one PGN replay, by the puzzle reveal's rule. `FlawMarker.type_line` (single game and
  Library list) and `FlawListItem.type_line` carry it.
- One wording on every surface (D-15, D-18 to D-20): the facepalm popover, its accessible name
  and the eval chart tooltip name the type line in the strip's words, and none when there is
  none. Copy table `TYPE_PART_COPY` in `frontend/src/lib/facepalm.ts`, shared with the avatar;
  "missed a chance to win material" became "missed a material win".

## Acceptance criteria

| # | Result | Evidence |
|---|--------|----------|
| AC-1 | pass | `tests/routers/test_library_facepalm_score.py::test_score_and_type_match_the_stored_flaw_model` |
| AC-2 | pass | same file: `test_unscorable_inputs_give_nulls` (4 cases), `test_invalid_input_is_rejected` (4 cases), `test_requires_auth` |
| AC-3 | pass | `useLiveFacepalm.test.ts` (marker fields, mover, unscored and mistake cases), `moveInfo.test.ts` ("gives a live-scored sideline blunder the flaw headline") |
| AC-4 | pass | `liveFacepalm.test.ts` (line sources, rating rung, every missing input, promotion UCI) |
| AC-5 | pass | Browser, dev, game 3257944 at 15...e5, sideline 16. Qd2: request sent with a 23-move best line and a 19-move refutation line, response score 0.9948 `allowed_loss`; board and move list show `???`, the strip badge opens the popover naming "Allowed loss". Screenshots `temp/uat266/qd2-facepalm.jpg`, `temp/uat266/qd2-type-line.jpg` |
| AC-6 | pass | `test_score_and_type_match_the_stored_flaw_model` (`allowed_material`), `test_missed_mate_type_line` (`missed_mate`), `ExplainBar.test.tsx` ("a blunder with a type part carries its score in parentheses after the badge"); layout changed by D-18 |
| AC-7 | pass | `tests/services/test_library_service.py::TestStoredBlunderTypeLine` (marker equals `stored_type_line`; none below the floor), `tests/services/test_blunder_check_feedback.py::test_stored_type_lines_match_the_single_blunder_rule_per_ply`, `explainBar.test.ts` ("names what a stored blunder loses…"). Browser, dev, game 3257944 ply 45: strip "Qc5??? (92%): loses material", ply 58 "Rf7??: Facepalm score 50%" (no type line). Fit measured in the DOM (scrollHeight against the clamp) at desktop, 375x647 and 475x663 for all four phrases with SANs up to "exd8=Q+" and 100%: none clipped. Screenshot `temp/uat266/strip-parens-and-chart-tooltip.jpg`; the clipped long phrase before D-18/D-19: `temp/uat266/strip-missed-material-clipped.png` |
| AC-8 | pass | `FacepalmExplanation.test.tsx` (four lines and null), `FacepalmBadgePopover.test.tsx`, `EvalChart.test.tsx`, `FlawCard.test.tsx`; payloads: `TestStoredBlunderTypeLine` (marker and Flaws item). Browser: strip popover "Loses material."; move-list badges named "…, loses material" / "…, missed a material win" or nothing; Flaws cards 3257944-24 "Loses material.", 3257944-38 no line; eval chart tooltip "Facepalm score 92% / loses material" |

Review fixes verified in the browser: after Reset, replaying 16. Qd2 showed the score at once with
zero new requests (D-13), and the lines sent are the final search's (D-12, line lengths above).

## Deviations from CONTEXT

- D-07 said "one request per node, kept per node". The independent review showed node ids restart
  at 0 on every `loadMainLine`, so the cache is keyed by (parent FEN, move, rating) instead (D-13).
- D-11 (type line in the strip) was added by the owner mid-build.
- D-14 to D-20 were added after the first build: game moves, the popover, the rule's source, the
  parentheses layout and the shorter missed-material wording. AC-6's strip text changed with D-18.
- The handover recommended the stored-column rule (B) for list surfaces. Measured, it disagrees
  with the approved rule on 21% of blunders, and the exact rule is cheap, so the exact rule is used
  everywhere (D-17).

## Review

One independent review (fresh agent, named claims to attack). Findings and outcome:

1. HIGH, fixed (D-12): `completedPv` gated on a non-null eval, which the engine sets from the first
   info line, so one-move lines could be sent; the node was then stuck unscored or a missed win read
   as zero.
2. MEDIUM, fixed (D-13): node-id reuse after a paste or game switch could hand one tree's score to
   another tree's move.
3. LOW, fixed by D-13: answer eviction without clearing the requested set.

It also confirmed as sound: FEN/PV attribution across navigation, Maia SAN keys (castling,
promotion, check suffixes), the server's argument order and lambda, and hostile-input handling
(11,583 fuzzed payloads, no 500).

Second review (fresh agent, seven named claims, on the D-14 to D-20 diff): no HIGH or MEDIUM
finding, all claims hold. It fuzzed `stored_type_lines` against `stored_type_line` over 9,000
cases (custom start positions, garbage lines, bad PGNs): no mismatch, no exception. LOW, fixed: a
stale docstring and positional row access in `query_flaws`. LOW, accepted: the PGN replay runs on
the event loop, about 2 to 6 ms per game, so a Flaws page at `limit=100` over 100 games could
block for a few hundred ms; at the default page of 20 the dev endpoints stayed near 0.2 s. Move
the loop to a thread if it shows up in prod timings.

## Learned

- `useStockfishEngine`'s `evalCp` is not a "search finished" signal; `isAnalyzing === false` is.
  `useLiveMoveFlaw`'s own severity still grades from mid-search evals (pre-existing, not changed
  here).
- Node ids in `useAnalysisBoard` are not stable across `loadMainLine`; `liveFlawByNode` on main has
  the same reuse gap for its `??` glyph (pre-existing, not changed here).

- A "cheaper approximation" is worth 15 minutes of measurement before it is argued about: the
  stored decaying mean is a different quantity from the swing at the deepest settled depth.
- The strip's headline has about 165 px next to Best / Punish on desktop and on a 375 px phone;
  any new wording there needs the DOM clamp check, not a look at one example.

## Deferred

- Tactic tags on live blunders (seed, "Alternatives set aside").
- The two pre-existing gaps under "Learned".
