# Phase 289 Summary: 12 new bots for the gaps

Built on 2026-12-24 on `phase/289-new-bots`, stacked on Phase 288, and merged to `main` the same day ahead of it (owner's decision). Released the same day (#584, `e2b308584` on `production`). Decisions D-1 to
D-13 and criteria AC-1 to AC-16 are in `CONTEXT.md`, the cast in `CAST.md`, every measurement in `CALIBRATION.md`, what is left for
the owner in `UAT.md`.

## What shipped

- **12 bots in three new rows**, 36 in all at nine levels: Gwen, Coco, Bean and Tuck (about 800), Knox, Onyx, Timber and Mira
  (about 1800), Finn, Vlad, Gunnar and Boris (about 2100, the "~2200 row" of the plan). Bios, all spoken lines, portraits, Exile skins with their own pictures.
  They host and talk in Train like the others.
- **A sampling temperature** (`samplingTemperature`, 1.5) for the bottom row only. It flattens Maia 700's probabilities before the style
  acts on them. Every other bot runs the old code path.
- **Labels cannot shift silently any more:** `gen_persona_calibration.py` refuses a bot that is out of order or shares its label with a neighbour
  of its column, where it used to pool them.
- **Calibration tools:** the harness starts again (missing `wilsonBounds` import), can use Maia on the GPU
  (`scripts/lib/maia_gpu_server.py`, `CALIBRATION_MAIA_SOCKET`), and `scripts/persona-match.mjs` plays bots against bots.
- **Portrait script:** two finished masters of the same column go along as reference pictures, and the API key is looked for from the
  working directory.
- No table, column, endpoint or migration, so no data canary.

## Ratings

Rating on the label's scale (Lichess), label rounded to 50. Error of one bot's rating: about 20 points in the bottom row, 36 to 44 in the others.

| Bot | Id | Setting | Games | Rating | Label |
|---|---|---|---|---|---|
| Gwen the Gosling | attacker-600 | Maia 700, temperature 1.5 | 528 | 799 | ~800 |
| Coco the Monkey | trickster-600 | same | 528 | 746 | ~750 |
| Bean the Hamster | grinder-600 | same | 528 | 743 | ~750 |
| Tuck the Hermit Crab | wall-600 | same | 528 | 775 | ~750 |
| Knox the Rooster | attacker-1500 | light search, engine Elo 1500 | 96 | 1792 | ~1800 |
| Onyx the Cat | trickster-1500 | same | 96 | 1784 | ~1800 |
| Timber the Beaver | grinder-1500 | same | 96 | 1784 | ~1800 |
| Mira the Meerkat | wall-1500 | same | 96 | 1826 | ~1850 |
| Finn the Shark | attacker-1700 | deep search, engine Elo 1900 | 101 | 2108 | ~2100 |
| Vlad the Bat | trickster-1700 | deep search, engine Elo **2100** | 96 | 2077 | ~2100 |
| Gunnar the Moose | grinder-1700 | deep search, engine Elo 1900 | 96 | 2094 | ~2100 |
| Boris the Bear | wall-1700 | same | 101 | 2171 | ~2150 |

Vlad is the one bot whose setting had to change: at 1900 he shared the label ~2050 with the Trickster below him (`CALIBRATION.md`).

**Changed after the phase, 2026-12-25:** Finn and Vlad play with `blend` 0.7 and Gunnar with 0.6 instead of 0.5, and are labelled ~2250, ~2300
and ~2200. Boris is unchanged. Measurements in `CALIBRATION.md`, "Second pass".

## Acceptance criteria

Tests are in `frontend/src` unless a path says otherwise. Browser checks ran on 2026-12-24 on the dev server of this branch against the
dev backend.

| # | Status | Evidence |
|---|---|---|
| AC-1 36 bots, nine levels, ascending, all different | met | `personaRegistry.test.ts` "has exactly 36 keys", "exactly 9 personas per style", "the 36 names are distinct", "the 36 species values are distinct", "calibratedLabel is ascending by rung"; 36 cards in the app. Accessories: seen by eye on the contact sheet, no test |
| AC-2 The 24 old bots play as before | met | `personaRegistry.test.ts` "the bots from before Phase 289 play with the same settings, without a sampling temperature, under the same label"; `selectBotMove.test.ts` "undefined draws the same moves from the same random numbers as before the setting existed" (against the old branch, written out in the test, with and without each style) |
| AC-3 The temperature reaches the engine, bottom row only | met | `selectBotMove.test.ts` "samplingTemperature" (4 cases, one that it never reaches the search); `PersonaDetailSurface.test.tsx`, `SparringTab.test.tsx`, `useBotGame.test.ts` (after a reload). In the app: Gwen's game and Coco's Sparring game both held 1.5, Coco's also after a reload and Resume. On `main` without the Sparring parts, see below |
| AC-4 Old labels unchanged, generator refuses | met | The 24 lines of `personaCalibration.ts`, the 24 fitted ratings and the source rows compared with copies from before the phase: identical. `personaRegistry.test.ts` pins settings and labels; `test_persona_labels.py` has the generator refuse a bot out of order and one with its neighbour's label. It did refuse Vlad's first setting |
| AC-5 The harness starts, its checks pass | met except one old failure | `calibration-persona-cell-schedule.check.mjs`, `maia-socket-session.check.mjs` and the determinism and ledger checks pass. `gem-parity.check.mjs` fails (0.3 against 0.1), as it does without this phase; not touched |
| AC-6 ~800 row, mean 750 to 850 | met | 528 games per bot, mean label 766 (`CALIBRATION.md`); with opening books 781 |
| AC-7 ~1800 row between its neighbours, mean 1750 to 1850 | met | 1792, 1784, 1784, 1826, each between its neighbours by more than 90 points, mean 1797 (`CALIBRATION.md`) |
| AC-8 ~2200 row between its neighbours, mean 2100 to 2300 | met, Vlad narrowly | 2108, 2077, 2094, 2171, each between its neighbours, mean 2112. Vlad is 39 points above the Trickster below him, no more than his own error |
| AC-9 Lines, bio, temperament, skin for each | met | `botGameCopy.test.ts` (every trigger, length limit, no claim of foresight), `personaRegistry.test.ts`, `themedPersona.test.ts` |
| AC-10 Portraits seen by the owner | met | The owner picked one of four drawings per bot, asked for accessories and three new meerkat-slot options, then: "Mira the Meerkat, accessories are fine". The 12 Exile portraits are derived from them and were not shown separately (U-2) |
| AC-11 Sparring's leaderboard rule | met on `phase/289-new-bots`, not part of the merge | `sparringCopy.test.ts` "holds for the rows of Phase 289 too", "lets exactly the bots with a lower limit for a rating always count". Comes with Phase 288 |
| AC-12 Layout | met | 36 cards, no overflow at 375x647, 375x553, 475x663, 704x845, 933x617, 1280x800 and 1920x1000, Classic and Exile; one dialog in Frozen Lake |
| AC-13 One game per new row | met | On the merged state: Gwen (31 plies, reload, resume, rematch; 1.5 kept each time), 36 cards at five sizes in Classic, Frozen Lake and Exile. Before that: Played by a script through the board: Gwen (163 plies) and Timber (57) to mate, Vlad's slot (55, at that time still named Jinx and at engine Elo 1900) to mate, Vlad again with his final setting (25, resigned by the player), Coco in Sparring (39 plies, resigned) |
| AC-14 No stale counts | met | Search for "24 bots/personas/named" and "six levels": two hits left, both about the past. The review had found one in the homepage FAQ |
| AC-15 The owner accepts the bottom row's odd moves | met | Owner, 2026-12-24: "the moves are ok" (U-1). The temperature stays at 1.5 |
| AC-16 Review done, gate green | met | Independent reviews by two fresh contexts, findings below. The gate passed on the two commits as merged, 2026-12-24: 8617 backend and 7946 frontend tests |

## Independent review

A fresh agent got the diff and the phase's claims to attack. Nothing wrong in how the bots play. Fixed in `e21bc8a96`:

1. The GPU server hung for ever when an inference failed, and its clients with it. It now ends, and the runs end with it. Test in
   `tests/scripts/test_maia_gpu_server.py`, red on the old source.
2. The documented sweep would have measured the bottom row without its temperature and overwritten its real rows. It leaves the row
   out now and keeps its rows. Check in `calibration-persona-cell-schedule.check.mjs`.
3. The homepage FAQ still said 24 bots.
4. Onyx and Mira claimed to have seen a move coming. Reworded, and the test's pattern is wider.
5. Two bots of a column could have shared a label. Refused now, in the generator and in the frontend test.
6. Comments that named animals no longer in the cast, and a wrong promise in `persona-match.mjs` about interrupted runs.

A second fresh agent read the two commits as they go to `main` and found nothing left behind in 288. Fixed: the rating popover said every
bot was rated by games against engines, which the bottom row never played. Added: the calibration tools in `docs/dev-tooling.md`.

## Deviations from CONTEXT

- **The cast is not the seed's.** After the first contact sheet the owner asked for three alternatives per bot and picked anew.
- **The temperature acts before the style, not after** (D-9), so that a style keeps its full effect.

- **Merged before Phase 288.** The branch was built on 288. For `main` it was put together again in two commits: the bot ratings from human
  games (`cf7b61b0b` without its Sparring parts), then this phase without its changes to Sparring. What 288 has to take over is in `UAT.md`,
  U-3.

## Learned

- With 24 games, a rating is good to about 80 points, with 12 to about 100 and with a lopsided score far worse: Boris stood at 2380 after 16
  games, at 2150 after 20 and at 2171 after 101. Don't change a setting on the first dozen games.
- Settings do not scale evenly: 200 points more engine Elo gave Vlad 25. And after 24 games at the first setting he stood 52 points higher than after 96.
- A bot rated against much weaker opponents gives almost no information. The bottom row had to be measured against its neighbour row.
- Maia is nearly all of a searching bot's time per move (75 ms per call in wasm, 1 to 2 ms on the GPU), so the GPU server is worth it for any
  later calibration.

## Deferred

- After a reload a bot forgets its style's opening book (`styleNameFor` in `useBotGameEngineDispatch.ts` finds the style by object identity,
  and a resumed game's settings come from JSON). Found by reading in the second review, the same on `main` for all bots since long before this
  phase; not fixed here.
- The homepage's picture of the Bots page still starts with the row of about 1050.
- Correcting the labels of the new rows from games against humans (`scripts/sparring/bot_strength.py`), when there are enough. The
  ~2200 row will take longest: 11 active players at that level.
- The resume question calls every bot "FlawChess Bot (<engine Elo>)" (`ResumeGate.tsx`), so Coco appears as 700. The same on `main` for all
  bots; not part of this phase.
