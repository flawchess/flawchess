# Phase 270 SUMMARY: Best / Punish on their own row in the move-info strip

Branch `phase/270-explain-strip-button-row`, 2026-12-02. Seed: `seeds/closed/SEED-261202-oqu-explain-strip-button-row.md`.

## What shipped

- **Strip layout** (`frontend/src/components/analysis/ExplainBar.tsx`). The strip is a column: the
  headline on its own full-width row (`HeadlineRow`, min 40px, `line-clamp-2` kept), and under it a
  button row (`analysis-explain-buttons`) with Best | Punish in equal halves (`flex-1`). Inside a line
  the row holds the stepper (Back, Forward) on the left half and Done on the right half; without a
  headline the row stands alone. A move without lines keeps the one-row strip (57px), so the strip
  grows only when buttons show (101px). Every testid and Umami target is unchanged (D-07); the
  headline wording is untouched (D-08).
- **Keep the current move in view when the list shrinks** (`VariationTree.tsx`,
  `useKeepActiveInViewOnShrink`). Found in UAT: the button row appears one render after the move
  changes (it waits for the tactic lines), so the move list had already scrolled the move into view
  against the taller list, and the strip then covered it (475x663: move at 464-492px, list bottom
  486px). A ResizeObserver on the list's scroller re-runs the keep-in-view on a shrink, and only
  when the move was in view before it, so a user who scrolled away is not pulled back.
- **Stale height notes corrected (D-16).** The `min-h-9` comment and the badge / leading comments in
  `ExplainBar.tsx` no longer claim the strip's height resizes the board; `frontend/CLAUDE.md`'s
  "Explain bar" example now says the strip may grow and shrink because it is the move list card's
  footer.
- No backend change: Best on every move (D-09 to D-11) was split out before implementation (D-17).

## Acceptance criteria

UAT in Chrome with same-origin iframes on the dev DB, games 642392 (Nd7?? at ply 23, missed
hanging-piece in 1 + allowed pin in 3) and 446330. Screenshots in `temp/phase-270/` (gitignored).

| AC | Status | Evidence |
|----|--------|----------|
| AC-1 | pass | 375x647, Nd7: headline "Nd7??: missed hanging-piece in 1, allowed pin in 3" on two lines above Best / Punish, `scrollHeight` 41 vs `clientHeight` 40 (the known 1px mono metric, no ellipsis shown); `temp/phase-270/ac1-375x647-flaw-headline.png` |
| AC-2 | pass | board / strip height, one-row move vs flaw move, final code: 375x647 273/57 vs 273/101; 933x617 461/57 vs 461/101; 1280x800 659/57 vs 659/101; 475x663 315 both. Before the review fix also 416x569 and 375x553 (256 both). No horizontal overflow, document height = viewport at every size. `ac2-933x617-flaw.png`, `ac2-1280x800-flaw.png` (taken before the 4px `min-h-10` change) |
| AC-3 | pass (from 375x647, D-18) | stepping game 446330 plies 21-26 (info, four flaw moves, info), final code: current move inside the list's scroller on every step at 375x647 (list 116 / 72px), 475x663 (90 / 46px), 933x617 (255 / 211px) and 1280x800 (356 / 312px). Before the scroll fix 475x663 failed (move 6px under the list's edge). Below that the list yields on flaw moves (416x569: 15px, 375x553: 0px before the 4px change), accepted by the owner as D-18; `ac3-375x553-flaw-list-collapsed.png`. Regression tests: `VariationTree.test.tsx` "re-scrolls when the strip under the list grows after the move changed" (fails with the fix reverted), "does not pull back a user who scrolled away from the current move (review)" (fails with the guard reverted), "leaves the scroll alone when the list grows" |
| AC-4 | pass | `ExplainBar.test.tsx` "stacks the full-width headline row above Best and Punish (D-01)", "gives Best and Punish equal halves of the row (D-14)", "on a flaw with one unusable line shows both buttons, the unusable one disabled, Best on the left (AC-4)" |
| AC-5 | pass | existing ExplainBar / useExplainBar tests green (testids, `explain-best` / `explain-punish` targets); UAT: Best on Nd7 opened the missed line at Rxf4, Punish landed on the refutation Qe6+ |
| AC-6 | pass | `ExplainBar.test.tsx` "inside a line the button row holds the stepper and Done, under the headline (AC-6)" plus the existing stepper tests; UAT at 375x647: Back disabled at the fork (O-O), Next at the fork entered the line (Rxf4), Done returned to Nd7, board 273px throughout; `ac6-375x647-punish-line-stepper.png` |
| AC-7 | pass | `/analysis` without a game at 375x647 and 1280x800: no strip (as on `main`, `resolveMoveInfo` returns null outside game mode), no overflow; `ExplainBar.test.tsx` "renders nothing when hidden and no move info is passed", "a move without lines keeps the one-row strip: no button row (D-13)" |

AC-9 to AC-11 moved to SEED-261202-b7t (D-17).

## Deviations from CONTEXT.md

- **D-17, scope cut before code** (owner): D-09 to D-11 assumed `game_positions.pv` exists on most
  plies. It does not: prod sample, pv on ~16% of rows and 99.5% of those at a mistake / blunder ply or
  the ply after it. Owner chose to rethink Best on every move separately (SEED-261202-b7t) and ship
  the layout. No backend endpoint, no availability rule.
- **D-18, short phones** (owner, after UAT): at 416x569 and 375x553 the board sits at its 256px floor,
  so the button row can only come out of the move list, which empties on flaw moves. Accepted; AC-3
  reworded to hold from 375x647 up.
- **Headline row is at least 40px in every state** (Claude, raised from 36px after the review): a
  one-line and a two-line headline give the same row (the phone frame's 16px `text-sm` makes two
  lines 40px), so the strip has exactly two heights, 57px and 101px, and the headline does not jump
  when the button row appears. The one-row strip grew by 4px (53 to 57px; `EXPLAIN_BAR_PX` already
  reserved 57px on phones, so the board is unchanged) and one-line flaws cost up to 19px of list.
- **VariationTree scroll fix** was not planned; it was needed for AC-3 once the strip changes height.

## Learned

- Check the data behind a "use the stored X" decision before planning around it: one SQL count would
  have caught the pv premise at the seed stage.
- The strip changes height one render after the move (the tactic-lines query), so anything that
  scrolls on move change has to react to size changes too.

## Follow-ups on main after the merge (owner, 2026-12-02)

Direct commits after the squash-merge, each driven by the owner looking at the new strip:

- `835e29d1e` The eval chart moved under the strip, at the bottom of the Moves card, so it no longer
  jumps when the strip grows. Browser check at 933x617 and 1280x800: chart top fixed (439 / 626px) on
  plain and flaw moves, current move visible, no page scroll.
- `2a2164d01` The headline names what a blunder loses or misses next to its tactics ("Ba6 ?? (43%):
  allowed fork in 1, loses material"), revisiting the D-08 wording rule now that the headline has the
  full width. The avatar's coverage rule (checkmate or hanging-piece tag on the same side) moved into
  `explainBar.ts` and is shared; the strip applies it to the tags it shows. Owner spot-check on real
  dev data: 174 scored blunders in 40 games, 28 changed, longest 65 characters, the three rendered at
  375px fit two lines. Tests: `explainBar.test.ts` "type part next to tags", `ExplainBar.test.tsx`
  "the type part follows the tactics, in neutral text, and no kind word".
- `9d85846f2` The strip and the chart sit on the header's lighter band (`bg-card-band`,
  `analysis-movelist-footer`). Analysis passes `noInitialTooltip` to `EvalChart`: with the chart under
  the strip, the tooltip revealed when the page opens on a ply covered the move's description until
  the first click. Test "with noInitialTooltip stays quiet on load" fails with the guard reverted.

## Deferred

- Best on non-flaw moves: dropped. SEED-261202-b7t was deleted by the owner on 2026-12-02 (its options were: pv else `best_move`, live Stockfish, store a pv
  per ply).
- Headline wording: the type part is done (follow-ups above); the spelled-out facepalm score stays out.

## Review

`/code-review` (default level) on `main...HEAD`: five nits, no defects; all fixed.

1. `analysisTakeoverBoard.ts` and `Analysis.tsx` comments claimed the reserve keeps the Moves tab's
   rows: reworded (the reserve is the one-row height; the button row comes out of the list, D-18).
2. Comments and `frontend/CLAUDE.md` said the strip is "outside the board's height budget": the phone
   board reserves a fixed one-row height for it. Reworded to "fixed reserve, growth beyond it comes
   out of a neighbour".
3. `min-h-9` (36px) was below a two-line headline on phones (40px), a 4px shift between flaws
   (UAT showed 97 vs 101px): now `min-h-10`; re-measured 57 / 101px at four sizes.
4. The shrink re-scroll also fired on viewport shrinks after the user scrolled away: now only when
   the move was in view before the shrink; test "does not pull back a user who scrolled away"
   proven by reverting the guard.
5. The observer did not re-attach if the current row rendered after the cursor moved: `nodes` added
   to its dependencies.

## Pre-merge gate

Full gate after the last code change (commit 002f382df), exit 0, no files modified: `ruff format`
(626 files unchanged), `ruff check --fix`, `ty check app/ tests/ scripts/`, `ty check analysis/`
(all "All checks passed!"), `check_function_size.py app/ --fail-over-depth 4`, `pytest -n auto -x`
(7137 passed, 8 skipped), frontend `npm run lint` (0 errors; 4 warnings from the stale ignored
`coverage/` folder), `npm run build`, `npm test -- --run` (400 files, 7232 tests passed), `npm run knip`.
