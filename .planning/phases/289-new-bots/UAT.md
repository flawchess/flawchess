# Phase 289 UAT: what the owner has to check

Open the Bots page of the branch: `http://localhost:5174/bots` (Vite of the worktree, `cd frontend && npx vite --port 5174`, with the usual backend
on :8000).

## U-1 Play the bottom row (AC-15)

- [x] (owner, 2026-12-24: "the moves are ok") A few games against Gwen, Coco, Bean or Tuck. They play Maia 700 with a temperature of 1.5, so now and then a move no human would
      choose. Is that acceptable, or does it feel like a random mover?
- [ ] Do they lose too fast, or is ~800 about right?

## U-2 Looks and voices

- [ ] The 12 Exile portraits (Settings, theme Pawn of Exile). You chose the normal ones; these were derived from them by the script.
- [ ] The lines of the seven bots that are not from the seed's cast.

## U-3 When Phase 288 takes in `main`

The bots were merged first. `phase/289-new-bots` still has them on top of 288 and stays until this is done.

- [x] `SparringTab.tsx` passes `...personaBotSettings(persona)` instead of the single settings. Without it Gwen, Coco, Bean and Tuck play in
      Sparring without their sampling temperature, as strong as the row above. Its test: `SparringTab.test.tsx`, "passes the sampling temperature
      of a bottom-row bot". Then `personaBotSettings.ts` may name Sparring in its comment again.
- [x] `sparringCopy.test.ts`, "holds for the rows of Phase 289 too"; the row counts in the comments of `PersonaRoster.tsx` (36 bots, 9 rows, 600 on
      top).
- [x] `Home.tsx` (the question how FlawChess helps) and `README.md`: 36 bots and Sparring both. `CHANGELOG.md`: one bullet about the new ratings,
      in the wording of `main`.
- [x] On `main` the row with the playing styles sticks to the top (`StyleHeaderRow` in `PersonaGrid.tsx`, `hooks/useIsStuck.ts`). 288's host sticks
      there too: put the row into `StickyRosterHost`, or it slides under the host. Its own `useIsStuck` can go.
- [x] A look at the Bots page and Sparring's setup with nine rows and the host that stays on top.

Done 2026-12-24, when `phase/288-sparring` was rebased onto `main` (`c240853c7`). `phase/289-new-bots` is no longer needed.
