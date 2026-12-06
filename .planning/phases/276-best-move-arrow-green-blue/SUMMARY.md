# Phase 276 Summary: green arrow for the move that should have been played, green/blue for Best and Punish

Closed 2026-12-06. Frontend only. Branch `phase/276-best-move-arrow-green-blue` (worktree
`../flawchess-276`).

## What shipped

- **Best-move arrow** on the analysis board: on a main-line inaccuracy, mistake or blunder, a
  thin green arrow for `eval_series[ply].best_move`, for both players' moves. Hidden off the
  main line, inside an opened Best / Punish line, under the move-quality hover, with a null best
  move and when it equals the played move. In the Best-line green and alpha (`TAC_MISSED_ARROW`)
  after the owner's last request at the close.
- **Palette**: missed is the best-move green (`MOVE_QUALITY_BEST`, a lighter step of the same
  hue for text), allowed is blue (Stockfish blue for arrows, a lighter blue for text). Teal and
  crimson are retired from chips, the strip, the eval-chart tooltip, miniboards, opened lines
  and the move-list tint.
- **Arrows ignore tactic presence** on the analysis board, the Library game card miniboard,
  the game overlay and flaw cards; the depth number alone marks a tactic. Flaw cards keep the
  played move in its severity colour.
- **Best / Punish buttons**: new `Button` variant `accent-outline` in green and blue; the line
  stepper and Done take the open line's colour.
- **Filter panel**: neutral tactic family tags are white when selected (`TAC_NEUTRAL` replaces
  `TAC_BLUE`); `TagLegend` motif rows carry no colour.
- **Board settings card**: "Next move arrow" (off by default, a change for every user) and
  "Best move arrow" (on), localStorage, part of Reset, one `settings-change` Umami event each.
- **Depth counters before a line is opened**: missed on the green arrow, allowed on the
  opponent's stored reply (a Stockfish arrow on that move takes it, else its own blue arrow).
- **Engine arrows drop the best and good badges** on the analysis board; only inaccuracy or
  worse gets an icon.

## Acceptance criteria

| # | Criterion | Status | Evidence |
|---|---|---|---|
| 1 | Arrow drawn | pass | `useAnalysisBoardArrows.test.ts` › "green should-have-played arrow": "a white %s gets one green arrow on eval_series[ply].best_move" and "a black %s gets the arrow too (both players, D-09)", each for inaccuracy, mistake, blunder |
| 2 | Arrow not drawn | pass | same describe: "not on a best, good or book move", "not at the root", "not on a sideline node", "not with a null best_move", "not when best_move is the played move", "not while a Best / Punish line overlay is active", "not while the move-quality hover preview is active", plus "not in free analysis" |
| 3 | Palette | pass (as revised by D-05) | `theme.test.ts` › "orientation colors" (allowed arrow IS the Stockfish arrow; allowed text a lighter blue; missed is the best-move green). `grep -rniE "teal\|crimson\|0\.15 200\|0\.22 10" frontend/src` returns only "steal" words and the unrelated `EndgameEloTimelineSection` fallback colour |
| 4 | Miniboard arrows ignore tactic presence | pass | `useGameOverlay.test.ts` › "useGameOverlay should-have-played arrow" (6 cases); `LibraryGameCard.test.tsx` › "LibraryGameCard miniboard arrows ignore tactic presence" (6 cases) |
| 5 | Flaw card | pass | `FlawCard.test.tsx` › "Board arrows": "the played %s is in its severity color without an allowed tactic", "… keeps its severity color with an allowed tactic", "draws a green best-move arrow…", "the best-move arrow is the same green with a missed tactic" |
| 6 | Opened lines | pass | `useAnalysisBoardArrows.test.ts`: "Best line with/without a motif", "Punish line with/without a motif", payoff cases; `tacticArrows.test.ts` › "buildPvArrow" (5 cases) |
| 7 | Buttons (as revised: accent-outline) | pass | `ExplainBar.test.tsx` › "Best is an accent-outline button in the missed color, Punish in the allowed color"; testids unchanged |
| 8 | Filter panel | pass | `FlawFilterControl.test.tsx` › "a selected tactic family tag is white, an unselected one is muted" |
| 9 | The arrow paints | pass | browser UAT (headless Chrome + CDP), `temp/276/uat/evidence.txt`: green arrow on an inaccuracy (white and black move), a mistake and a blunder of real games; on the mistake (`d3e4`) and blunder (`b1e1`) its squares equal the Best line's first move. Final alpha: `temp/276/check/alpha-desktop-*.png`, fill `rgba(0, 92, 0, 0.8)` |
| 10 | Every recoloured surface looks right | pass | 1280x800 and 375x647 screenshots in `temp/276/uat-mint/` (all surfaces, incl. opened Best/Punish lines, game card, flaw cards, tag legend, filter panel; no console errors), re-shot after the switch to the best-move green in `temp/276/uat/`, `temp/276/sheet-3..5`, and `temp/276/check/` (depth counters desktop and phone, Settings Board card, button hover) |
| 11 | Gate | pass | pre-merge gate, see below |
| 12 | Owner spot-check | pass | the owner judged the green, the two hues and the five-arrow board on the dev app over several rounds (section "Revised on the running app" in CONTEXT.md) and asked to close the phase after a last alpha change |
| 13 | Changelog | pass | four bullets under `## [Unreleased]` › Added, one rewording of the tactic-line check-mark bullet |

## Review

`/code-review` (default level) on `main...phase/276`: five findings.

- **Fixed** (important): with best/good badges filtered out before `mergeEngineBadges`, a
  flawed engine line ending on the top arrow's square put its `?!` / `??` on the best arrow.
  Now the full ranked list is merged first and the quiet badges are dropped afterwards. Test
  "a flawed line ending on the best arrow's square does not badge the best arrow", proven by
  reverting (fails without the fix).
- **Fixed** (important): the green arrow and the depth counters gated on `isOnMainLine()`,
  which reads a ref synced after render, so a deep link onto a flaw ply could miss them on the
  load commit. Now gated on the render's own `mainLine[currentMainlinePly] === currentNodeId`.
  Test "drawn on the load commit, while isOnMainLine still reads the previous (empty) tree",
  proven by reverting.
- **Not changed** (nit): the stand-alone allowed-reply arrow is drawn in the Stockfish blue
  even with Stockfish off. That fallback was a recorded decision (CONTEXT, depth counters), so
  the counter does not depend on the live search; flagged to the owner.
- **Deferred** (nit): an under-promotion flaw whose best move is the queen promotion on the
  same squares gets no green arrow (squares-only comparison in three places). Rare.
- **Deferred** (pre-existing): a Flaws card filtered to one tactic orientation still shows the
  other orientation's depth number on its arrows.

Pre-merge gate after the last code change (`f4f592dfe`), in the worktree: ruff format (635
files unchanged), ruff check, ty (app/tests/scripts and analysis), function-size gate (1749
functions, no breaches), `pytest -n auto -x` (7522 passed, 9 skipped), frontend lint, build,
`npm test -- --run` (404 files, 7357 tests passed), knip (clean).

## Deviations from CONTEXT.md

- D-05 / AC-3: allowed **text** is a lighter blue (readability, about 6:1 against about 3:1);
  only the arrow is the exact Stockfish blue.
- D-07 / AC-7: Best and Punish got a coloured border and hover (`accent-outline`), not just
  coloured icon and label (owner).
- D-08: the green is the best-move green itself (owner, after seeing mint, lime and sage).
- D-11: a Board settings card was added after all, with the next-move arrow now off by default
  (owner).
- D-01 look: first a receding 0.4 alpha, then back to the Best-line alpha at the close (owner).
- Added scope (owner): depth counters before a line is opened; engine arrows drop best/good
  badges on the analysis board.

## Learned

- A tactic colour that only appears in 26% of flaws ties nothing together; tying the colours to
  the two arrows every flaw shows made the palette carry meaning.
- The best-move green (L 0.40) is about 2:1 as text on the dark cards; chips need a lighter step.
- A white name in `TagLegend` vanishes in the light popover; legend rows take the popover's text
  colour.

## Deferred

- The green arrow on sideline moves (main line only).
- Best on inaccuracies as a button (stored lines exist almost only at mistakes and blunders).
- `useGameOverlay().boardArrows` is not rendered on the analysis page; removing it is out of
  scope.
- The Train free-explore arrows still carry best/good badges (Phase 273's surface).
- Review nits above: under-promotion green arrow, the Flaws card's orientation-filtered depth
  labels.
