# Phase 289: 12 new bots for the gaps

Seed: `SEED-261224-n4r` (cast, simulation of the bottom row, D1 and D2, defaults). Promoted by the owner on
2026-12-24. Branch `phase/289-new-bots`, stacked on `phase/288-sparring`, which merges first.
**Changed by the owner the same day:** the bots go to `main` before Phase 288, together with the bot ratings they are labelled on.

**Limits for this phase (owner):** no merge, no push, no deploy. No change to the main checkout. No backend change and no
migration (`games.persona_id` is free text). The 24 existing bots play and are labelled exactly as before.

## Goal

Three new rows of four bots, one per style: about 800 for beginners, about 1800 and about 2200 for the gaps between the
existing rows. 36 bots at nine levels.

## Decisions

### Settled by the owner (seed and assignment, not reopened)

| # | Decision |
|---|---|
| D-1 | All three rows ship together |
| D-2 | The bottom row is Maia 700 with sampling temperature 1.5, as a setting of its own that only this row has. An agreed exception to "Locked, do not revisit" in `selectBotMove.ts`. The value moves only if the row clearly misses 800. No other weakening |
| D-3 | One plain list, weakest on top, no jump to the player's level |
| D-4 | Portraits match the 24 existing masters: same pipeline, two masters of the same column as reference images. The owner sees them next to their neighbours before the content is polished |
| D-5 | The labels of the 24 existing bots do not change. A new bot that lands out of order gets another setting, never another label |
| D-6 | Only the 12 new bots are measured. The bottom row plays today's bottom row, because the engine anchors are too strong for it |
| D-7 | Ids 600, 1500 and 1700. The number is only the row. The ~2200 row gets its label from the usual formula and is corrected when enough strong players have met it |
| D-8 | New bots join the Train voices by temperament and the daily host rotation (the host of a given day changes once) |

### Taken for the owner (Claude, overridable)

- **D-9 Temperature first, then style.** The temperature reshapes Maia's probabilities, the style multipliers act on the
  result, so a Gwen likes checks as much as a Ziggy. The other order would shrink every multiplier.
- **D-10 The opening book stays as it is for the bottom row.** A book move is drawn from known openings that Maia 700 finds
  plausible, without the temperature. It costs little strength and keeps the four characters recognizable. The odd moves start
  when the bot leaves its book.
- **D-11 The temperature is no field of a stored game.** `BotGameSettings` carries it like `blend`, so a resumed game keeps it. Custom
  bots have no such setting.
- **D-12 Order is enforced, not smoothed away.** The label generator used to pool bots that came out in the wrong order (PAVA). It now
  stops when pooling would touch a bot, so a new row can never shift an old label silently (D-5).
- **D-13 Maia on the GPU for this calibration.** An optional backend of the harness (`CALIBRATION_MAIA_SOCKET`); the default stays the
  browser's wasm. Maia is nearly all of a searching bot's time per move. Its probabilities are compared with the wasm ones first.

## Deferred

- Correcting the labels of all three rows from games against humans (`scripts/sparring/bot_strength.py`), when there are enough.
- Stronger bots above today's top row (SEED-114).

## Acceptance criteria

"Test" is an automated test, "app" a check in the running app, "run" a calibration run with its numbers in `SUMMARY.md`.

| # | Outcome | Checked by |
|---|---|---|
| AC-1 | 36 bots at nine levels in ascending order, four per level, all names, species and accessories different; the old ids are unchanged | test, app |
| AC-2 | The 24 existing bots play as before: same engine Elo, blend, style and no temperature; `selectBotMove` without a temperature draws the same move from the same random numbers as before the change | test |
| AC-3 | The temperature acts on the bottom row only, reaches the engine from the Bots page, from Sparring and after a reload, and does not touch the search budget | test |
| AC-4 | The labels of the 24 existing bots are byte-identical in the generated file; the generator refuses an out-of-order bot | test |
| AC-5 | The calibration harness starts and its checks pass | run |
| AC-6 | The bottom row measured against today's bottom row, with styles: the row's mean label is 750 to 850 | run |
| AC-7 | The ~1800 row measured with light search and styles, each bot between its neighbours of the column, row mean 1750 to 1850 | run |
| AC-8 | The ~2200 row measured with deep search and styles, each bot between its neighbours of the column, row mean 2100 to 2300 | run |
| AC-9 | Every new bot has a line for every trigger within the length limit, a greeting, a bio, a temperament, an Exile skin with a rarity | test |
| AC-10 | 12 portraits in the style of the others, regular and Exile, seen by the owner next to their neighbours | owner |
| AC-11 | The strength of Sparring's leaderboard rule and the "too weak to count" marking work for the new bots | test, app |
| AC-12 | The Bots page with nine rows at phone and desktop width in Classic and Exile, no overflow | app |
| AC-13 | One game per new row played in the browser | app |
| AC-14 | No place in the app, README or docs still says 24 bots or six levels | search |
| AC-15 | The owner has played the bottom row and accepts its odd moves | owner |
| AC-16 | Independent review done, findings fixed or listed; pre-merge gate green after the rebase onto `main` | log |
