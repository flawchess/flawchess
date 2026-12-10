---
id: SEED-261207-b7g
status: closed
closed: 2026-12-07
planted: 2026-12-07
planted_during: explore session (players asking for bot games in their statistics), branch phase/273-threat-check-mvp
trigger_when: next product phase after Threat Check (Phase 273) merges
scope: about one phase. Two user booleans + a Settings card, removal of the Opponent filter from every filter panel, one change to the Rated predicate in apply_game_filters, FlawChess games treated as bot games instead of a platform exclusion. Follow-up to SEED-163.
---

# SEED-261207-b7g: Bot games via two settings toggles instead of the Opponent filter

Promoted 2026-12-07 to Phase 278 (`.planning/phases/278-bot-games-settings-toggles/`). The open questions
are settled there (D-06 server-side resolution, D-07 guests get the card).

Replace the Opponent filter with two persistent settings: bot games in the Library lists
(default on) and bot games in statistics (default off). Players find their bot games and
flaws without touching a filter, statistics stay free of bot games unless the player opts
in, and the choice sticks across sessions.

## Why This Matters

- Players ask for their bot games, FlawChess bots included, in their statistics (openings,
  endgames, flaw stats). Today FlawChess bot games can never reach a statistic, whatever the
  filters say.
- The filter store is module memory and resets on every load
  (`frontend/src/hooks/useFilterStore.ts`), so a player who wants bot games has to pick
  "Both" again each session, and that still does not include FlawChess games.
- Owner (2026-12-07): most players do not want bot games in their statistics, "we often
  experiment against bots and take the games less seriously". But they must find their bot
  games and flaws in the Library easily, FlawChess bot games above all.
- FlawChess bot games have stored flaws that no filter combination can show in the Flaws tab.

## What Was Established (2026-12-07)

Code (`app/repositories/query_utils.py`, `app/services/library_service.py`):

- `DEFAULT_EXCLUDED_PLATFORMS = ("flawchess", "pgn")` removes FlawChess games from every
  analytics population by platform, also under Opponent = Both or Bot.
- Library Games tab opts FlawChess back in (`LIBRARY_GAMES_BASE_PLATFORMS`,
  `resolve_library_platforms(surface="games")`). The Flaws list and the Library Stats tab use
  `surface="analytics"`, so they never see FlawChess games.
- `native_games_bypass_opponent_and_rated` (Library Games and Flaws queries only) lets
  `flawchess` and `pgn` rows ignore the Opponent and Rated filters, with a hint under the
  Rated toggle (SEED-163 2b/2c).
- Frontend defaults are `rated: true, opponentType: 'human'`
  (`frontend/src/components/filters/FilterPanel.tsx`), set by SEED-163.
- Percentile chips use a fixed slice, `g.rated AND NOT g.is_computer_game`
  (`app/services/canonical_slice_sql.py`). No filter reaches it.
- Each Library tab renders its own `LibraryFilterPanel`; lists (Games, Flaws) and statistics
  (Stats) are separate tabs.

Prod, non-guest users:

| Bot games | Games | Users |
|---|---|---|
| chess.com, unrated | 2,662 | 257 |
| lichess, unrated | 7,529 | 220 |
| lichess, rated (BOT accounts) | 687 | 38 |
| FlawChess, unrated | 1,883 | 138 |

- About 95% of bot games are unrated, so Opponent = Both with Rated on still hides almost
  all of them.
- 454 of 679 users have at least one bot game; 69 have 25% or more, 51 have 50% or more;
  12 have fewer than 30 human games but 30 or more bot games.
- FlawChess games: 1,883, all fully analysed, 1,845 with stored flaws, 1,285 with both
  ratings. 419 games by 34 users in the last 30 days.
- Bot games per month (Sep / Oct / Nov / first week of Dec): FlawChess 432 / 540 / 416 / 106,
  chess.com 206 / 242 / 59 / 0, lichess 287 / 164 / 48 / 6. chess.com stopped exposing bot
  games through its API in autumn 2026 (owner); part of the lichess drop may be users who
  have not re-synced.

Umami, `filter-change` events since 2026-09-06 (all pages): 85 Opponent changes, about 60 to
"Both", 9 to "Bot". On the Library Games and Flaws tabs: Rated 41 changes (33 to All, 5 to
Casual), Opponent 26 changes (18 to Both, 7 to Bot, 1 back to Human). The filter is used
almost only to undo the default.

## The Idea

1. **Remove the Opponent filter** from every filter panel.
2. **T1, "bot games in the Library lists", default on.** Governs the Library Games and Flaws
   tabs.
3. **T2, "bot games in statistics", default off.** Governs Openings (with its matching-games
   list), Endgames (with its games list), Global Stats and the Library Stats tab.
4. **The Rated filter applies to human games only.** A bot game passes at every Rated value.
5. **FlawChess games are bot games**, governed by the toggles like chess.com and lichess bot
   games, no longer excluded by platform.

Alternatives set aside:

- **One setting that changes the Opponent default from Human to Both, filter kept.** First
  proposal. Left the Library question open: with the setting off, a finished FlawChess game
  would need an exemption to show up.
- **Lists as an archive without Opponent and Rated, statistics keep both.** Rejected by the
  owner: many players want to go through their flaws without what they played against bots.
- **Games tab as archive, Flaws tab like statistics.** Superseded by the two toggles.
- **Toggles as per-surface defaults of an overridable Opponent filter.** Owner: probably
  confusing. Also, the filter store is shared across pages, so an override made on Openings
  would carry into the Library and defeat separate defaults.
- **A setting that turns both Opponent and Rated off.** Brings back unrated human games,
  which score about +5.6 pp higher (SEED-163), only to let bot games in.

## Settled Decisions (2026-12-07)

Owner's decisions:

- **D1. Remove the Opponent filter everywhere; add T1 (lists, default on) and T2
  (statistics, default off).** Accepted cost: "only bot games" can no longer be shown
  (9 uses in three months).
- **D2. Scope.** T1: Library Games and Flaws tabs. T2: Openings, Endgames, Global Stats,
  Library Stats tab, each with its matching-games list. Known consequence: by default the
  Flaws list includes bot flaws and the Library Stats tab does not, so their counts differ.
  Also known: with T1 on by default, players who want flaws without bot games have to find
  the setting, and turning T1 off removes bot games from the Games tab as well. One toggle
  for both tabs was preferred over a third toggle.
- **D3. A one-line pointer to the setting** in each filter panel, in the Opponent filter's
  place (for example "Bot games: shown. Change in Settings.").
- **D4. "Bot games" means every game with `is_computer_game`**: FlawChess bots, lichess AI
  and BOT accounts, the old chess.com computer games. No FlawChess special case. The Rated
  filter never applies to them, which puts the 687 rated lichess BOT-account games on the
  bot side.
- **D5. FlawChess platform chip deferred.** It would bring back "only FlawChess games" in
  the lists. Pick it up if players ask for it.

Defaults settled by Claude, overridable:

- Two booleans on `users`, one card on the Settings page next to leaderboard privacy.
- Percentile chips, benchmarks, Train pools and the strength estimate stay on rated human
  games.
- The "no rated games against humans" empty state
  (`frontend/src/components/ui/no-human-rated-games-state.tsx`) points to T2; its copy names
  the Opponent filter today and has to change.
- With T2 on, opponent-side statistics (opponent clock, flaw comparison against the
  opponent) reflect bot behaviour, and zones calibrated on rated human games are applied to
  a population that includes bot games. No special case; the player opted in.
- "Casual" shows unrated human games plus bot games (when the surface's toggle is on). This
  follows from D4.

## Constraints

- **Pasted games still need their Rated exemption.** `pgn` rows are stored `rated=False,
  is_computer_game=False`, so the toggles do not cover them. Removing
  `native_games_bypass_opponent_and_rated` outright would hide pasted games under the Rated
  default even with the Pasted chip on. Keep a Rated bypass for `pgn` rows in the Library
  lists (or fold it into the D4 rule) and reduce the hint to pasted games. Correction to
  what was said in the session ("the exemption flag and its hint are removed").
- **One seam.** The Rated-for-humans-only rule and the bot predicate live in
  `apply_game_filters`; no per-router or per-service checks.
- **`test_every_platform_has_an_analytics_disposition`** and the
  `ANALYTICS_INCLUDED_PLATFORMS` / `AnalyticsPlatform` pair assume `flawchess` is excluded
  by platform. Moving it changes that invariant; `current_strength_repository` and
  `train_pool` import `ANALYTICS_INCLUDED_PLATFORMS` and must keep excluding FlawChess games.
- **No hidden filter values.** The `opponentType` field leaves the store, so a stale value
  cannot apply unseen.

## Open Questions

- Where the toggle is resolved: the server reads the user's settings per surface, or the
  frontend keeps sending `opponent_type` (`human` / `all`) from the profile. Server-side
  cannot drift between surfaces; decide in planning.
- Whether guests can reach the settings card, and what they get if not (the defaults).

## Related

- SEED-163 (closed): set the Human + Rated defaults, the Library exemption and its hint;
  this seed replaces the Opponent half of it.
- SEED-091 (closed): FlawChess bot play, how bot games are stored.
- `app/repositories/query_utils.py`, `app/services/library_service.py`
  (`resolve_library_platforms`), `app/repositories/library_repository.py` (the two
  `native_games_bypass_opponent_and_rated` call sites),
  `frontend/src/components/filters/FilterPanel.tsx`, `LibraryFilterPanel.tsx`,
  `frontend/src/components/settings/LeaderboardPrivacyCard.tsx`.
