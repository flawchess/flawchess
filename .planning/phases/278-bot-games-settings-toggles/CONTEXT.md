# Phase 278: Bot games via two settings toggles instead of the Opponent filter (SEED-261207-b7g)

Promoted 2026-12-07 on the owner's "promote the seed to a phase and implement it on a separate
worktree from main". Worktree `../flawchess-278`, branch `phase/278-bot-games-settings-toggles`.
Backend (one migration, two `users` columns), frontend. The seed's trigger was "after Phase 273
merges"; the owner promoted it earlier, Phase 273 stays open in the main checkout.

## Problem

See the seed. In short: the Opponent filter resets to Human on every load, ~95% of bot games are
unrated so "Both" alone does not show them, and FlawChess bot games can never reach a statistic or
the Flaws list because they are excluded by platform.

## Facts the decisions rest on (2026-12-07)

- Prod `games` by platform / `is_computer_game` / `rated`: every `flawchess` row is
  `is_computer_game = true, rated = false` (1,924); `pgn` rows are all `false / false` (98); lichess
  has 713 rated bot games (BOT accounts). So "bot game" = `is_computer_game` covers FlawChess games
  without a platform special case.
- `apply_game_filters(opponent_type=...)` has about 150 call sites across 20 files. Callers outside
  the user-facing surfaces: `current_strength_repository` ("human"), `blunder_check_repository`
  ("human"), `endgame_ranked_service` ("all" with `game_ids`, neutral filters).
- The Library Games and Flaws lists use `native_games_bypass_opponent_and_rated` (two call sites in
  `library_repository`); `resolve_library_platforms(surface="games")` adds `flawchess`, the
  `analytics` surface does not.
- The frontend platform chips send `platform = null` when both chips are on (`applyPlatformToggle`),
  a single chip sends `["lichess"]` or `["chess.com"]`.
- `OpeningInsightsRequest` is `extra="forbid"`; every other request body ignores unknown fields and
  unknown query params are ignored by FastAPI.
- The Flaws tab probes "does the user have any engine-analysed game" with an unfiltered
  `/library/flaw-stats` call (`UNFILTERED_PROBE_FILTERS`, opponent "both", rated null). That
  endpoint belongs to the Library Stats surface.
- The Settings panel (`SettingsPanel.tsx`) is a dialog/sheet; `LeaderboardPrivacyCard` writes
  through `PUT /users/me/profile` and renders nothing for guests.
- Endgames' Stats tab already reads the fixed ranked sample (`/endgames/ranked-stats`); only the
  Endgames Games list (and `/endgames/stats`) follow the filters.

## Decisions

Seed decisions D1 to D5 (owner, 2026-12-07) are carried as D-01 to D-05. D-06 onward settle the
seed's two open questions and the implementation details (Claude, overridable).

- **D-01 Remove the Opponent filter everywhere; add T1 "bot games in the Library lists" (default
  on) and T2 "bot games in statistics" (default off).** "Only bot games" can no longer be shown.
- **D-02 Scope.** T1: Library Games and Flaws tabs (`/library/games`, `/library/flaws`). T2:
  Openings (every openings and opening-insights endpoint, the matching-games list included),
  Endgames (`/endgames/stats`, `/endgames/games`), Global Stats (`/stats/*`) and the Library Stats
  tab (`/library/flaw-stats`, `flaw-comparison`, `facepalm-comparison`, `tactic-comparison`).
- **D-03 Pointer line** in every filter panel: "Bot games: shown" / "Bot games: hidden", then
  "Change in Settings", for the toggle that governs that panel. Amended at the owner's browser
  check (2026-12-07): below the last filter, not in the Opponent filter's place.
- **D-04 Bot game = `is_computer_game`.** The Rated filter applies to human games only: a bot game
  passes at every Rated value when its surface's toggle is on. "Casual" therefore shows unrated
  human games plus bot games.
- **D-05 No FlawChess platform chip** (deferred). Consequence: a single platform chip (chess.com or
  lichess) hides FlawChess games, which belong to neither platform. With both chips on (the
  default, `platform = null`) they are included.
- **D-06 The server resolves the toggle (seed open question 1).** Each router endpoint knows its
  surface and reads the user's two columns; `apply_game_filters` takes
  `include_bot_games: bool` in place of `opponent_type`. Reasons: a surface cannot pick the wrong
  toggle in a hook, queries do not wait for the profile before they fire, and a stale PWA client
  that still sends `opponent_type` gets the right behaviour because the parameter is ignored. Cost:
  TanStack query keys do not carry the toggle, so saving a toggle invalidates every query.
  `OpeningInsightsRequest` keeps an ignored, deprecated `opponent_type` field so a stale client's
  request is not rejected by `extra="forbid"`.
- **D-07 Guests get the card (seed open question 2).** The booleans live on the guest's `users`
  row and survive a promotion in place; nothing about bot games is account-specific.
- **D-08 One seam.** The bot predicate and the Rated-for-humans-only rule live in
  `apply_game_filters`:
  `NOT is_computer_game AND <rated condition>` OR (`include_bot_games` AND `is_computer_game`).
  With `include_bot_games` and no Rated filter there is no predicate at all.
- **D-09 Platform dispositions.** `DEFAULT_EXCLUDED_PLATFORMS` becomes `("pgn",)`. A new
  `BOT_ONLY_PLATFORMS = ("flawchess",)` names platforms whose games are all bot games, governed by
  the toggle. `ANALYTICS_INCLUDED_PLATFORMS` / `AnalyticsPlatform` keep meaning chess.com and
  lichess: the platforms with rated human games, used by current strength, Train pools and the
  blunder check. The invariant test checks every `Platform` value is in exactly one of the three.
  The explicit-list twin of `platform=None` is `ANALYTICS_INCLUDED_PLATFORMS + BOT_ONLY_PLATFORMS`.
- **D-10 Pasted games keep a Rated bypass in the Library lists.** `pgn` rows are `rated=false,
  is_computer_game=false`, so the toggles do not reach them. The flag becomes
  `pasted_games_bypass_rated` (Library Games and Flaws only). The hint under the Rated toggle is
  dropped (owner, 2026-12-07 browser check).
- **D-11 `resolve_library_platforms` loses its `surface` argument.** Both Library surfaces start
  from the same base (chess.com, lichess, flawchess); bot games are decided by the toggle.
- **D-12 Fixed populations stay as they are.** Percentile chips (`canonical_slice_sql`),
  benchmarks, the endgame ranked sample, current strength, Train pools and the blunder check keep
  rated human games (`include_bot_games=False` or their own predicate). Current strength passes
  `ANALYTICS_INCLUDED_PLATFORMS` explicitly so its `AnalyticsPlatform` cast no longer depends on
  every FlawChess game being a bot game.
- **D-13 Rating history follows T2** like the rest of Global Stats. It is per platform
  (chess.com, lichess), so FlawChess games never reach it; with T2 on, lichess/chess.com bot games
  add points at the user's own rating of the day.
- **D-14 The Flaws tab probe** (amended during implementation). The no-analysis empty state only
  shows when the list is empty, so the case to fix is narrower than first written: a player whose
  analysed games are all FlawChess bot games (T1 on, T2 off) and whose filters match nothing got
  "no engine analysis" instead of "No flaws matched", because the probe is a Library Stats endpoint
  (T2). The empty state now also requires the account-wide eval-coverage `analyzed_count` (every
  platform, FlawChess games included) to be 0. The probe stays: that count leaves out lichess-eval
  games.
- **D-15 Empty state copy.** `NoHumanRatedGamesState` names the Rated filter and the "Bot games in
  statistics" setting instead of the Opponent filter.
- **D-16 Umami.** The settings card sends `settings-change` with `setting` = `bot-games-lists` /
  `bot-games-statistics` and `value` on/off, like the leaderboard switch. The `opponent-type`
  filter-change target is removed.

## Deferred

- FlawChess platform chip (D-05), until players ask.
- A link in the pointer line that opens the Settings dialog directly; plain text first.
- Removing the deprecated `opponent_type` field from `OpeningInsightsRequest` (one release later).

## Acceptance criteria

1. **AC-1** Migration adds `users.bot_games_in_lists` (not null, default true) and
   `users.bot_games_in_statistics` (not null, default false); upgrade and downgrade run.
   Evidence: migration test / `alembic upgrade head` + `downgrade -1` on dev.
2. **AC-2** `GET /users/me/profile` returns both booleans; `PUT /users/me/profile` writes each one
   alone and leaves the other unchanged. Evidence: router tests.
3. **AC-3** `apply_game_filters` with `include_bot_games=False` returns human games only, with the
   Rated filter applied; with `True` it adds every bot game at every Rated value (rated, casual,
   all), lichess rated BOT games included. Evidence: query_utils tests.
4. **AC-4** FlawChess games reach the default population when `include_bot_games=True`
   (`platform=None`), and never when it is False; `pgn` stays excluded by default. Evidence:
   query_utils tests, invariant test over the three platform tuples.
5. **AC-5** `/library/games` and `/library/flaws` follow `bot_games_in_lists`; `/library/flaw-stats`
   (and comparisons), `/openings/*`, `/insights/openings`, `/endgames/stats`, `/endgames/games`,
   `/stats/*` follow `bot_games_in_statistics`. Evidence: one router test per endpoint family that
   flips the user's column and sees a FlawChess game appear or disappear.
6. **AC-6** A pasted game still shows in the Library lists under Rated = Rated when the Pasted chip
   is on. Evidence: existing pasted tests adapted, passing.
7. **AC-7** Current strength, the endgame ranked sample, the blunder check and Train pools return
   the same rows as before for a user with bot games. Evidence: their existing tests pass; current
   strength gets a test with a FlawChess game present.
8. **AC-8** No filter panel renders an Opponent control; each shows the pointer line with the
   state of its own toggle ("shown" in the Library Games/Flaws panels by default, "hidden" on
   Openings, Endgames, Global Stats and Library Stats). `FilterState` has no `opponentType`.
   Evidence: FilterPanel tests, `tsc -b`, browser UAT.
9. **AC-9** The Settings panel has a "Bot games" card with two switches (guests included); flipping
   one saves through the profile PUT and the open page refetches with the new population.
   Evidence: component test, browser UAT on dev.
10. **AC-10** Flaws tab: a user whose only analysed games are FlawChess bot games sees their flaws
    under the defaults (T1 on), and "No flaws matched" (not the no-analysis empty state) when the
    filters match nothing. Evidence: FlawsTab test (revert-proven), browser UAT.
11. **AC-11** `NoHumanRatedGamesState` copy names the Rated filter and the statistics setting.
    Evidence: component test.
12. **AC-12** A request carrying the old `opponent_type` (query param or `OpeningInsightsRequest`
    body field) still succeeds. Evidence: router test.
13. **AC-13** Owner spot-check of the copy (card labels and helpers, pointer line, hint, empty
    state) before merge.
