# Activity Pulse

The superuser-only activity dashboard at **https://flawchess.com/activity**:
the two long-term trends, rolling DAU/WAU/MAU, weekly user flow, retention, the signup → import funnel, guest conversion,
bot games, Train sessions (Personalized Puzzles, Blunder Check, Threat Check and Sparring) and
imports. An internal analytics page, not a product
feature.

It is an ordinary page of the app — no separate server, no separate deployable.
It ships with the SPA and reads the production database in-process.

## Layout

| File | Role |
|---|---|
| `app/services/activity_queries.py` | Every SQL query, returning JSON-able rows, plus the `Payload` TypedDict |
| `app/services/activity_stats.py` | `build_readonly_engine()`, `build_payload()`, `StatsCache`, and the two tuning constants (`CACHE_TTL_SECONDS`, `PROMOTED_AT_SINCE`) |
| `app/services/activity_trends.py` | The two trend queries of "Are we getting better?" |
| `app/services/activity_sparring.py` | The Sparring queries |
| `app/routers/admin_activity.py` | `GET /api/admin/activity/stats`, gated on `current_superuser` |
| `frontend/src/pages/activity/ActivityPage.tsx` | React host: page shell, data fetch, range and audience controls |
| `frontend/src/pages/activity/charts.js` | Chart toolkit: line, bar, diverging flow bar, grouped bar, horizontal bar, 100% stacked rows, funnel, sparkline. Classic script, not an ES module — the layout harness loads it via `vm.runInContext` |
| `frontend/src/pages/activity/render.js` | Render layer. Exposes `window.__fcApp.mount() → {update, destroy}` |
| `frontend/src/pages/activity/ActivityLayout.tsx` | Section, card and the empty elements `render.js` fills, built on the app's `Card` |
| `frontend/src/types/activity.ts` | TypeScript mirror of the `Payload` TypedDict |
| `frontend/scripts/check-activity-layout.mjs` | Headless layout harness — asserts chart geometry fits phone widths |

### The React / imperative seam

React owns the static shell, the fetch and all controls. `render.js` owns
the charts, and addresses the DOM by id (`#c-actives`, `#t-funnel`, `#conv-big`,
`#tip`, …) — renaming an id in the JSX silently drops a chart.

The audience toggle is React state, passed on with `handle.setAudience()`.

### Look

The page has no stylesheet or fonts of its own. It uses the app's components (`Card`,
`ToggleGroup`, `Button`, `Input`, `ChartTooltipBox`), and the markup that `render.js` and `charts.js`
write uses Tailwind classes, so it follows the selected theme. The chart colors are
`ACTIVITY_CHART_COLORS` in `lib/theme.ts`: the WDL colors plus five series colors
(`--activity-1` to `--activity-5` in `index.css`, one set for the dark themes and one for the light
ones). They are `var(--…)` strings, so a theme switch repaints the charts without a redraw.

The charts keep their own SVG toolkit instead of Recharts.

## Checking mobile layout

```bash
cd frontend && npm run check:activity-layout
```

Loads the real `charts.js` through a minimal DOM shim and renders every chart
with synthetic worst-case fixture data at 320/360/390/414px CSS-pixel viewports.
It asserts that every chart's `<svg>` fits within its container width (no
horizontal scrolling), that no text is clipped outside the chart, and that no
two same-baseline labels (x-axis ticks, category labels) overlap — then exits 0,
or prints the concrete violations and exits 1. Text widths are estimates (`textPx` in `charts.js`),
upper bounds measured over the fonts of all six themes; measure again when a theme gets a new font. It needs no server, no database
and no browser. Pass `-- --checks fit` or `-- --checks labels` to run one
assertion group at a time; the default is `all`.

## Safety

- **Read-only by construction.** The engine sets `default_transaction_read_only`
  on every connection, so any write is rejected by Postgres rather than reaching
  production. It is a dedicated `pool_size=1` engine — it never borrows the
  app's request session. Verified: `CREATE TEMP TABLE` is refused.
- **Superuser-gated at the API.** Auth is Bearer JWT, so the HTML document
  itself cannot be gated server-side; the hard gate is on
  `GET /api/admin/activity/stats` (`current_superuser`, which also 403s
  impersonation tokens). The page shell carries no data.
- **Account identifiers only where a person wrote something.** The charts get no
  account identifiers: `fetch_activity` renumbers `user_id` densely per request.
  The Disagree reports and the user feedback carry the real user ID and
  username, so an admin can follow up. No email address is returned.
- **No poll.** The page fetches once on mount and again only when someone clicks
  Refresh — `staleTime: Infinity`, `refetchOnWindowFocus: false`,
  `refetchInterval: false`, all pinned explicitly rather than inherited from the
  query client's defaults. A tab left open costs nothing.
- **One connection, cached.** Results are reused for `CACHE_TTL_SECONDS` (300s),
  so open tabs do not multiply load on the production database.

## Reading the numbers

- Activity tracking starts at the first row in `user_activity`; there is no
  history before it, so MAU fills its first window at the left edge.
- The current day is always partial.
- **Both retention cards split by how a user started.** A guest who registered
  later stays on the guest side (`_GUEST_COHORT`). Until 2026-12 they used the
  current `is_guest` flag, which moved the guests most likely to return to the
  registered side: 17% of guests back within 14 days instead of 23%.
- **Weekly user flow** counts full 7-day weeks back from the last complete day.
  New + retained + resurrected is that week's active users, and new +
  resurrected − churned is the change against the week before. "New" means the
  first row in `user_activity`, so accounts older than the table show as new in
  the week tracking began.
- **Retention by entry month** is week-N retention (active on days 7(N−1)+1 to
  7N after the first tracked day), not the cumulative "seen again within N
  days" of the card above it. A point needs 20 users with that whole week
  behind them (`MIN_COHORT_USERS` in `render.js`).
- **Completed sessions by account age** uses `TENURE_NEW_DAYS` and
  `TENURE_ESTABLISHED_DAYS` in `activity_queries.py`; all four Train modes count, Sparring with its completed games.
- **Purged accounts stay in the funnel.** A purge (the guest cleanup after 30
  idle days, or `DELETE /api/games`) deletes the games and the `import_jobs`
  rows, but `users.first_import_started_at` and `users.lifetime_games_imported`
  survive it, and all four funnel stages read only those. The last stage is
  `lifetime_games_imported >= FUNNEL_GAMES_THRESHOLD`, not a count of `games`
  rows. Only accounts purged before `RETAINED_FACTS_SINCE` (2026-09-17, in
  `activity_queries.py`) are excluded: their stamp is the migration's estimate
  and no import fact was kept. The footnote on the page counts them. Until
  2026-12 every purged account was excluded, which left mostly the engaged
  guests in the guest funnel (69% with an imported game, against 44% of all
  guest sessions).
- **A purge removes history from the feature charts.** A purged guest's bot
  games, Train rows (all four modes) and import jobs are deleted, so the bot,
  Train and import charts lose that guest's part of every past day about 30
  days after the guest's last visit. The newest month therefore holds guest
  activity that older months no longer show. `user_activity` is not purged:
  active users, weekly flow and retention keep their history.
- A guest promoted to a registered account keeps its original row and
  `created_at` (`app/services/guest_service.py`). The funnel keeps it in the
  guest column (`_GUEST_COHORT`), and so do the retention cards and the guest
  registration trend; the signups chart and the active-user charts
  read the current `is_guest` flag and show it as registered. Both promotion paths (Google and email/password) stamp
  `users.promoted_at` on that same row (a nullable timestamp, not a boolean, so
  it also supports a promotion-date time series and time-to-conversion), and the
  conversion metric reads `promoted_at IS NOT NULL` directly. The migration
  backfill recovered history only for Google promotions (the pre-flag detection
  rule: not a guest, empty password hash) — and even for those, `promoted_at`
  was set to the row's `created_at` (signup date), not the true historical
  promotion date, which is unrecoverable. So the series before the flag shipped
  (`PROMOTED_AT_SINCE` in `activity_stats.py`) remains a floor, not the true
  rate, and any promotion-timing metric is only meaningful for rows promoted on
  or after that date.

### Are we getting better?

Two rates over the whole history (`app/services/activity_trends.py`). They
ignore the selected range, because a trend over 30 days would be two points.
Each has a 95% Wilson interval as a shaded band, and a point needs
`MIN_COHORT_USERS` (20) users.

- **New guests who register** (`fetch_guest_registration`): share of guests
  promoted within a day of their first visit, in fixed two-week entry groups
  from the first full day of `promoted_at` recording (2026-08-24). A guest
  counts once that day is over, so the newest group is still filling. Prod,
  2026-12: 91% of those who register do so within an hour, median under 3
  minutes, so this measures the first impression, not lasting value. The source
  filter reads `users.first_touch`; guests from before 2026-09-27 have none and
  show only under "All".
- **Registered users who come back** (`fetch_returning_users`): of the
  registered accounts active in one week, the share active again in the next.
  Only accounts at least `TENURE_ESTABLISHED_DAYS` (30) old when the first of
  the two weeks began, so a wave of signups does not move the line. Weeks count
  back from yesterday, as in the weekly user flow.
- **Dashed lines** are the `RELEASES` list in `render.js`. Add a line there when
  a release changes what users can do. They show when, not why: traffic sources
  and seasons change too.
- **Size of a visible change:** at about 40 guests a week, a rise of 10 points
  needs roughly two months of new guests to stand out from chance, 5 points more
  than half a year.

### Train session outcomes

All three Train modes (`drill_sessions` for Personalized Puzzles,
`blunder_check_sessions` for Blunder Check, `threat_check_sessions` for Threat
Check) show the same three outcomes, derived at query time in `app/services/activity_queries.py`:

- **Completed:** stored `status = 'completed'`.
- **Open:** stored `status = 'open'` and `expires_on` after the reference date.
- **Abandoned:** stored `status = 'expired'`, or stored `status = 'open'` with
  `expires_on` on or before the reference date.

**Why not the stored status.** Expiry is lazy. Both `expire_stale_sessions`
functions (`app/repositories/train_repository.py` and
`app/repositories/blunder_check_repository.py`) flip open to expired only when
the same user next composes a session, so a user who never returns keeps a
permanently `open` row. In prod at planning time, 331 puzzle rows were stored
`open` with `expires_on` already past, against 5 genuinely open; 230 of the 331
had never been started. The dashboard engine is read-only, so the fix is at
query time only: no write, no sweep job.

**Reference date.** The UTC date of `build_payload`'s `now_utc` (the same
derivation the router and `resolve_window` use, so the dev-clock override
holds), bound as a parameter. `expires_on` is a user-local date, so a row can be
off by one day at the timezone edge. That is accepted.

**Puzzle "started" rule.** `/train` composes and persists a `drill_sessions` row
on page mount, so an untouched row is a page view, not a session. A puzzle
session counts only if it is `completed`, OR has `entered_at` set, OR has a
`drill_solves` row with `solved_at` set. The completed and solve fallbacks are
needed because `entered_at` exists only since 2026-09-27 and 384 completed rows
have it NULL. A pre-2026-09-27 expired row that was entered but has no solve
cannot be told apart from a page view and is excluded. Blunder Check sessions
all count as started: they are created only by an explicit `POST /sessions`.
Threat Check sessions are prepared ahead in the background; a `prepared` row has
no `session_date` until Start is pressed, so the date bounds leave it out.

### Personalized Puzzles difficulty by source

`fetch_puzzle_difficulty` groups the puzzles solved in the selected range
(window start, no lead-in) by `drill_solves.source`: own flaw (`SR_ITEM`), red
herring, similar player's blunder (`FOREIGN_BLUNDER`), retired sharp filler.
There is no ownership axis, unlike the Blunder Check card, because the source
already fixes it: an SR item is always the solver's own game, a red herring
comes from the cross-user pool, a similar player's blunder is another non-guest
user's game near the solver's rating, and a sharp filler is a lichess puzzle
with no game. The sharp filler row is labelled "(retired)": the source is no
longer served, so it shows older solves only and is never merged into the
similar player's blunder row. Each row is a 100% stacked bar of move quality
(good, inaccuracy, wrong), good first so the rows compare from one left edge.
Rows from before the tiered grade (`move_quality` NULL) fall back to
`correct_move`. The right-verdict share is in the table only. Rows under
`PZ_DIFF_MIN_SOLVES` (20, `render.js`) are drawn faded.

### Blunder Check metrics

The page calls them **sequences**; the database and code call the same thing
a window (`blunder_check_windows`, `window_count`, `WindowOutcome`). The list
below uses the code names where it points at columns.

- **Sessions by outcome** (`fetch_blunder_check_sessions`): per `session_date`;
  "sequences composed" is `sum(window_count)`.
- **Sequences judged** (`fetch_blunder_check_windows`): windows with
  `outcome IS NOT NULL`, bucketed by the day they ended (`ended_at`). This is
  the same definition as the weekly leaderboard's `fetch_week_bc_aggregates`,
  so the dashboard and the boards agree.
- **Score %:** `sum(points_scored) / sum(points_possible)` over judged windows,
  per day, not rolling, so a change shows in the rate on the day it ships. A day
  without judged windows has no point.
- **Outcome mix:** Cleared, Caught, Missed and False alarm map to
  `WindowOutcome` values 0 to 3.
- **Difficulty by sequence type and ownership** (`fetch_blunder_check_difficulty`):
  judged windows in the selected range (window start, no lead-in) grouped into
  four rows: red herring or blunder window, own or foreign game. A red herring
  is `window_case = HERRING` (no blunder in the window), so it can only end
  Cleared or False alarm; the three blunder cases (allowed, pure miss, mixed)
  are pooled so each row keeps a usable sample. Own is `is_own`. Each row is a
  100% stacked bar with the success outcome first (Cleared for herrings, Caught
  for blunder windows), so success shares compare from one left edge. Rows
  under `BC_DIFF_MIN_WINDOWS` (20, `render.js`) are drawn faded. It is
  aggregated over the range, not per day: split four ways, daily cells are too
  small to compare.

### Threat Check metrics

The same four cards as Blunder Check, over `threat_check_sessions`,
`threat_check_session_windows` and `threat_check_answers`.

- **Sessions by outcome** (`fetch_threat_check_sessions`): shares its SQL with
  the Blunder Check query.
- **Sequences judged and score %** (`fetch_threat_check_windows`): windows with
  `outcome IS NOT NULL` by `ended_at` day, the definition of the weekly
  leaderboard's `fetch_week_tc_aggregates`. `points_possible` covers every
  question of the window, reached or not, plus the better move.
- **Outcome mix:** Cleared, Missed, Wrong arrow, False alarm and Timeout map to
  the Threat Check `WindowOutcome` values 0 to 4: the wrong answer that ended the
  window, or none.
- **Difficulty by question type and ownership** (`fetch_threat_check_difficulty`):
  answered questions by `answered_at`, grouped by the key's `QuestionVerdict`
  (threat, none, unclear) and `is_own`. It counts questions, not windows, because
  every window ends at a real blunder (Phase 273 D-58) and so has no type.
  Correct pools Caught, Correct none and Accepted unclear; a smaller threat
  (1 of 3 points, the window goes on) is its own segment. A wrong answer ends the
  window, so later questions are reached only by solvers who passed the earlier
  ones. Rows under `TC_DIFF_MIN_QUESTIONS` (20, `render.js`) are drawn faded.

### Bot games and Sparring

A finished Sparring game is stored like any other bot game. "Games per day" shows
them as a segment of their own (`fetch_bot_games`, the link is
`sparring_games.game_id`); its results, average bot rating and human score, the
"Bot games" tile's human score and "Human score by bot rating" cover the regular
games only, because Sparring prompts the player before each move. "Which opponent
do they pick?" includes Sparring.

### Sparring metrics

Six cards that answer two questions: is the mode played, and is its tuning right?
All rows are dated by the game's `session_date` (`app/services/activity_sparring.py`).

- **Games by outcome** (`fetch_sparring_sessions`): Completed = `counts_to_goal`.
  Abandoned = left unfinished, or resigned before move 10. An open game has no
  expiry, so it counts as Open on its own day and the next (`OPEN_GAME_DAYS`),
  then as Abandoned.
- **First game and return** (`fetch_sparring_return`): players whose first-ever
  game started in the range. The return share leaves out players whose first day
  is still running.
- **Score % per day and by question type** (`fetch_sparring_checks`): only the
  points of a whole turn are stored, so the split into threats, guesses, critical
  moves and blunders comes from the mode's own `score_turn`. Consequence: after a
  change of the point rules these two cards show the older games by the new
  rules, while boards, belts and the belt card keep the stored points. The
  blunder check only takes points away, so it is shown as the share of moves
  without a blunder.
- **Games by belt threshold** (`fetch_sparring_game_scores`): the stored Score %
  of completed games in steps of `BELT_LADDER`. Only games that could earn a belt
  by setup and length (all three checks, `SCORE_FULL_GAME_POINTS`); lost and
  drawn ones count too.
- **Checks switched off** (`fetch_sparring_switches`): share of started games.

**Reading the tuning:** a question type near 100% no longer tells players apart.
"No threat" far above "Threat to find" means that players press No threat too
readily, and "several good" far above "one critical" is the same for the guess.
Most games Under 60% make the first belt too hard; a pile at Brown and Black
makes the ladder too easy. One heavy player can carry a day: check the user count
in the first card.

### User feedback

`fetch_feedback` (`app/services/activity_feedback.py`) returns all `feedback` rows
of the selected range, newest first: text, rating, entry point, user ID, username
and the page it was left on. `page_url` comes from the client, so `FeedbackList.tsx`
links it only when it resolves to this site and shows it as plain text otherwise.
React renders this card too, because the text comes from users and `render.js`
writes `innerHTML`; the Disagree reports below are rendered the same way.

**Disagree reports** (`fetch_disagree_reports`,
`app/services/activity_disagree_reports.py`): all `disagree_reports` rows of the
selected range, newest first, from Threat Check solutions and from Sparring turns
that lost points (Phase 292). Each row has its source, the user ID and username of
the reporter, the key the player saw, their answer and two links to the analysis
board: the game at the question (the bare FEN once the game is deleted), and the
board after a pass, which is what the grader judges. A Sparring row also has the
turn's points, the guess with its key, the move with its cost and the best move,
because the game review shows them only to the player. Where no threat was graded
(the check is off, or the player was in check) the key and the second link are
missing. To regrade the reports about a threat under the current rules, use
`scripts/threat_check/triage_reports.py`; reports about a guess or a move are only
listed here.

Both lists show the 3 newest entries and put the rest behind "More"
(`ReportList.tsx`).

In a preset range both lists have no end date: rows made
under the dev clock carry its shifted date and would otherwise be missing. A
custom range keeps its end date.

### Train first-session funnel (SEED-166, D-19)

Puzzle-only: it reads `drill_sessions`; Blunder Check and Threat Check sessions
are not included.

The "First-session drop-off and return rate" card in the Train sessions section
(`fetch_train_funnel` in `app/services/activity_queries.py`, `train_funnel` on
the payload) turns SEED-166's one-off production readings into a live,
repeatable query: moving the global window filter before and after a release
IS the before/after comparison, with no second tool and no manually re-run SQL.

- **Cohort:** users whose FIRST-EVER `drill_sessions` row (by `session_date`,
  ties broken by `id`) started on or after the selected window's start date. A
  user whose first session predates the window is excluded entirely, even when
  a later session of theirs falls inside the window.
- **First-session 0-solve share:** of that cohort, the share whose first
  session has no `drill_solves` row with `solved_at IS NOT NULL`.
- **Second-session return share:** users with >= 2 `drill_sessions` rows at
  `status = 'completed'`, over users with >= 1 — i.e. of everyone in the
  cohort who *finished* a first session, how many came back and finished a
  second.
- **All-time control line:** the identical query run a second time with
  `data_start` (the dataset's first tracked day) as the cutoff instead of the
  window start, so it can never drift out of sync with the windowed numbers —
  it is computed live from the same code path, never hardcoded.
- **Right-censoring caveat:** a user whose first session lands near the end of
  the selected window has had no opportunity to return yet, so the windowed
  return share is a floor for recent windows, not a settled rate.

The SEED-166 frozen production baselines (52/123 = 42% first-session 0-solve;
26/53 = 49% second-session return; read 2026-09-12) remain in
`.planning/seeds/SEED-166-train-first-session-retention.md` as the historical
record of the one-off manual reading this card replaces — they are
deliberately not hardcoded anywhere on the card itself.

## Query cost

`build_payload()` runs more than 30 SQL statements one after the other on a single
connection. Measured on production through `pg_stat_statements` (2026-12-21:
1,885 users, 6,471 `user_activity` rows, 1.28M games), an uncached load takes
about 0.2 s of query time. The slowest statements are the daily bot games
(67 ms mean, it pays for the cold `games` pages of the four bot queries) and the
first-session funnel (35 ms, run twice); everything else is under 15 ms.

Until 2026-12 `fetch_funnel` counted each user's `games` rows and scanned the
whole table for it: 1.6 s mean, up to 14.7 s, and 2.7 GB of heap read per
uncached load, more than `shared_buffers`. It now reads
`users.lifetime_games_imported` (2.5 ms). Do not join `games` or
`game_positions` into a dashboard query without a per-user index path.

Two things bound the cost: the TTL (one query round per five minutes no matter
how many tabs are open) and the absence of a poll. `fetch_activity` returns
**one row per (user, day)** to the browser, which is what makes the client-side
cohort and retention maths possible, so the payload size grows with the
active-user base. If the page ever feels slow, check the payload size before
optimising SQL.
