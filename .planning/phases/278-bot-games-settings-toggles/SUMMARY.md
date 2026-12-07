# Phase 278 SUMMARY: bot games via two settings instead of the Opponent filter

SEED-261207-b7g, promoted and built 2026-12-07 in the worktree `../flawchess-278`
(branch `phase/278-bot-games-settings-toggles`, from `main` `4d04c6c32`).

## What shipped

- **Backend.** `users.bot_games_in_lists` (default true) and `users.bot_games_in_statistics`
  (default false), migration `e8b2c6f4a913`. `apply_game_filters` takes `include_bot_games: bool`
  in place of `opponent_type`; `bot_and_rated_predicate` holds the rule "the Rated filter applies to
  human games only, bot games pass at every Rated value when included" (D-04, D-08). Platform
  dispositions: `DEFAULT_EXCLUDED_PLATFORMS = ("pgn",)`, new `BOT_ONLY_PLATFORMS = ("flawchess",)`,
  `ANALYTICS_INCLUDED_PLATFORMS` unchanged (D-09). Each router endpoint resolves its surface through
  `include_bot_games_for(user, "lists" | "statistics")` (D-06); POST bodies carry a server-set
  `include_bot_games`. The pasted-games Rated bypass is `pasted_games_bypass_rated` (D-10);
  `resolve_library_platforms` lost its `surface` argument (D-11). Fixed populations (current
  strength, ranked endgame sample, blunder check, Train pools, percentile slices) keep rated human
  games; current strength passes `ANALYTICS_INCLUDED_PLATFORMS` explicitly (D-12).
- **Frontend.** The Opponent filter is gone from `FilterState` and every panel; a one-line
  `BotGamesPointer` ("Bot games: shown/hidden. Change in Settings.") takes its place, reading the
  toggle of the panel's own surface (D-03). Settings has a "Bot games" card with two switches,
  guests included (D-07), saving through `PUT /users/me/profile` and invalidating every other query
  (the toggle is not in any query key). The Rated hint names pasted games only; the
  `NoHumanRatedGamesState` copy points to the Rated filter and the statistics setting (D-15). Umami:
  `settings-change` with `bot-games-lists` / `bot-games-statistics`, `opponent-type` target removed
  (D-16).
- **Flaws tab (D-14, amended).** The no-engine-analysis empty state also requires the account-wide
  eval-coverage `analyzed_count` to be 0, so a bot-games-only player whose filters match nothing gets
  "No flaws matched".

## Acceptance criteria

| AC | Evidence |
|----|----------|
| AC-1 migration up/down | UAT clone of the dev DB (`flawchess_uat278`): `alembic upgrade head` → `downgrade -1` (0 `bot_games%` columns) → `upgrade head`; 31 existing users read `t|f`. |
| AC-2 profile GET/PUT | `tests/routers/test_users_router.py::TestProfileBotGamesSettings` (each field alone, the other unchanged). |
| AC-3 predicate | `tests/repositories/test_query_utils.py::TestBotGamesPredicate` (rated × toggle, lichess rated BOT game). Revert-proven: breaking the predicate failed 4 tests. |
| AC-4 platforms | `TestPlatformDispositionConstants` incl. the three-tuple invariant; flawchess in the default population only with the toggle, pgn excluded, single platform hides flawchess. |
| AC-5 surfaces | `tests/routers/test_bot_games_scope.py::test_endpoint_resolves_its_surface` (16 endpoints, recorder on the resolver) and `test_settings_move_a_flawchess_game_between_surfaces` (real columns through the profile PUT). Revert-proven with a wrong library surface. Browser UAT counts below. |
| AC-6 pasted | `tests/repositories/test_library_include_pasted.py`, `test_pasted_platform_exclusion.py` adapted and passing. |
| AC-7 fixed populations | Existing current-strength, endgame-ranked, blunder-check and Train tests pass; `test_current_strength_repository.py` Noise 5 (rated non-bot flawchess rows stay out). |
| AC-8 panels | `BotGamesPointer.test.tsx` (4 surface × setting cases, null before the profile), `PastedChip`/`FilterPanel.tracking`/`Endgames.filterVisibility` tests, `tsc -b` clean. Browser UAT: Library Games panel "shown", Library Stats "hidden" by default; Openings and Endgames Games read "shown" after the statistics toggle; no `filter-opponent` element anywhere. |
| AC-9 settings card | `BotGamesCard.test.tsx` (4 tests: state, guests, PUT + invalidation + Umami, error fallback). Browser UAT: switching "Include bot games in statistics" in the dialog saved (profile `stats=true`), and the open Library Stats page refetched without a reload (window line "since Oct 2025" → "since Nov 2025"; pointer "hidden" → "shown"). |
| AC-10 Flaws tab | `FlawsTab.test.tsx` "shows "No flaws matched", not no-engine-analysis, for a bot-games-only player": fails with the fix reverted, passes with it. Browser UAT with a user owning only 93 analysed FlawChess games (probe `analyzed_n` 0, eval coverage 93): 234 flaws listed under the defaults; Classical-only filter shows "No flaws matched". |
| AC-11 empty state copy | `no-human-rated-games-state` component test; browser UAT on the bot-only user's Library Stats tab. |
| AC-12 stale clients | `test_endpoint_resolves_its_surface` sends `opponent_type=human` to all 16 endpoints, all 200. |
| AC-13 copy spot-check | Owner, in the browser on 2026-12-07: drop the pasted-games Rated hint, move the pointer line below the last filter, drop the Settings card's helper paragraph (all done, `PastedChip.test.tsx` asserts the order and the missing hint). The owner tests a mostly-bot-games account on prod after the deploy. |

Gate (2026-12-07, before the review fixes): ruff format/check, ty (app/tests/scripts and analysis), nesting gate (1,755 functions, no breach), `pytest -n auto -x` 7,570 passed / 9 skipped, frontend lint, build, knip, vitest 7,373 passed. After the fixes: affected backend suites 988 passed, ty clean, frontend vitest 7,375 passed, lint, build, knip clean; the full gate is rerun right before the squash-merge.

Browser UAT counts (user 28 on the clone, Rated = Rated):

| | Library Games | Flaws list | Endgames mixed | Global Stats | Library flaw-stats n |
|---|---|---|---|---|---|
| defaults (lists on, statistics off) | 5,328 | 17,087 | 2,942 | 5,303 | 5,303 |
| statistics on | 5,328 | 17,087 | 2,994 | 5,402 | 5,404 |
| both off | 5,227 (= rated human games) | 16,829 | 2,942 | | |

Screenshots: `temp/278/uat-0*.jpg|png` in the worktree (gitignored).

## Independent review

`/code-review high` on the branch diff (2026-12-07): 1 important, 7 nits.

1. **Important: two Alembic heads once Phase 273 merges.** Both `e8b2c6f4a913` (278) and
   Phase 273's `1d97bdf0d10d` have `down_revision = "d5f7b9c1e486"`. Not fixable here while 273 is
   unmerged; whichever phase merges second re-points its migration's `down_revision` to the other
   one's revision. Recorded in STATE.md as a merge step for Phase 273.
2. Empty state told a user with the statistics setting on to turn it on. **Fixed:** the Settings
   sentence is left out when `bot_games_in_statistics` is on; test revert-proven.
3. Flaws tab says "No flaws matched" when the cause is the Library setting off or the Pasted chip
   off. **No change:** the panel's pointer line says "Bot games: hidden" right in the panel that
   the message points to, and for the Pasted chip "adjust filters" is the right advice. The old
   no-analysis call to action was wrong in both cases (the games are analysed).
4. Bot result dialog links "Saved to your Library" to a list that hides the game when the Library
   setting is off. **No change:** the player turned that setting off; the pointer line explains the
   list. A per-game link is a separate change.
5. Blunder check's `recent_rated_games` relied on the predicate alone to keep FlawChess out.
   **Fixed:** passes `ANALYTICS_INCLUDED_PLATFORMS` explicitly, like current strength (D-12).
6. `include_bot_games` was client-settable on the request bodies; only each router's override
   protected it, and the `BookmarkPhaseEntryRequest` field was dead. **Fixed:** a shared
   `ServerResolvedBotGames` base drops a client-sent value before validation (a forgotten override
   now hides bot games instead of following the client); the dead field is removed.
   `test_client_cannot_set_include_bot_games` revert-proven.
7. Saving a toggle invalidates every query, Train and Blunder Check included. **No change:** those
   populations do not depend on the toggles (D-12), so the refetch returns the same data and
   TanStack's structural sharing keeps the components as they are; a key allowlist would go stale
   the first time an analytics hook is added.
8. Switch labels were not clickable. **Fixed:** `<label htmlFor>` on both; test revert-proven.

## Deviations from CONTEXT

- D-14 was first written as "a list with matches never shows the empty state"; the empty state was
  already gated on an empty list, so that change was a no-op (its test passed with the change
  reverted). The real gap is the zero-match case for a bot-games-only player; fixed with the
  eval-coverage count instead. CONTEXT D-14 and AC-10 amended.
- Owner changes at the browser check: the Rated hint for pasted games is gone (D-10) and the
  pointer line sits below the last filter (D-03). The Bot games card has no helper paragraph
  under its switches, so the UI no longer explains that the Rated filter applies to human games
  only; the changelog does.
- README's feature line and four stale code comments that named "Human + Rated" defaults were
  updated along the way.

## Learned

- The dev DB was at Phase 273's alembic head, foreign to this branch; browser UAT ran on a clone
  (`createdb -U postgres`, `pg_restore --role=flawchess`, `alembic stamp --purge`) with the worktree
  backend on :8002 (`ENVIRONMENT=development`, `PYDANTIC_AI_MODEL_INSIGHTS=test`) and a Vite config
  override on :5178. Composite FKs `(game_id, user_id)` on `game_positions` and `herring_pool` do not
  cascade on update, so moving games between users needs `session_replication_role=replica`.

## Deferred

- FlawChess platform chip (D-05); a Settings link in the pointer line; removing the deprecated
  `opponent_type` field from `OpeningInsightsRequest` one release after deploy.
