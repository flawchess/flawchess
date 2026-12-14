# Phase 282: Threat Check as a Train mode (SEED-261204-z0n, part 2)

Promoted 2026-12-11 on the owner's "promote phase 282", the day Phase 273 (the beta-only MVP) merged.
Branch `phase/282-threat-check-train-mode`. Precedent: Phase 251, which did the same for Blunder Check
(`.planning/milestones/v2.30-phases/251-blunder-check-schedule-streak-and-leaderboards-seed-261108-d/251-CONTEXT.md`).

## Goal

Turn the beta-only Threat Check drill into the third Train mode for everyone, guests included: its own
session size on the shared schedule, part of the streak, two leaderboards with medals, a live mode card
with Spike as its coach, rules explained on the first start, and a way for players to report a key they
disagree with. The grader keeps being corrected after the launch, so stored keys carry a rules version.

Not in this phase: level 2 (the player's own ideas), the TypeScript port of the grader and the routine
game (SEED-261204-eji), a cooldown against Blunder Check (273 D-08), re-serving a window, ordering
windows by difficulty, a "Train this" link from the Library.

## Facts the decisions rest on (2026-12-11)

- **What 273 left**: six `threat_check_*` tables (Alembic head `a4c6e8f0b392`); every route of
  `app/routers/threat_check.py` depends on `current_beta_user`; the drill lives at `/train/threat-check`
  behind a beta tab (`TrainSubnav`), non-beta users are sent to `/train`. A session is a row with
  status prepared, open or completed and a fixed `window_count` (6, `THREAT_CHECK_SESSION_WINDOWS`). It
  has no session day and no expiry.
- **One session ahead**: `threat_check_prep.prepare_next_session` runs as a background task after a
  finish; a Start without a prepared session composes from own leftovers and the pool, or answers 409
  "No Threat Check windows available yet" and schedules a pool refill. Preparing 12 windows cost 44 s of
  engine CPU on dev (54 searches); at the close a 6-window session was ready 18 to 25 s after a finish.
- **Pool matching**: a pool window fits a trainer when its `responder_elo` is within `FOREIGN_RATING_BAND`
  (150) of the trainer's level (`trainer_level`). Nothing is on prod yet: the pool is empty there.
- **Blunder Check's integration, the pattern to follow**:
  - `train_settings.blunder_check_per_session` (0 to 30, default 6), `blunder_check_level`,
    `blunder_check_notice_from`, `blunder_check_streak_from`; CHECK `ck_train_settings_some_mode_on`
    forbids both sizes at 0.
  - `blunder_check_sessions.session_date` and `expires_on`; `blunder_check_service.resize_for_settings`
    applies a size change to an open session (251 D-06).
  - `train_scheduler.day_is_complete(puzzles_done, bc_done, puzzles_size, bc_size)` is the one streak
    rule, fed by `train_repository.complete_days_for` (lazy walk) and `day_complete_on` (eager credit and
    the reminder). `_bc_size_for_day` reads 0 before `blunder_check_streak_from`, so days before the
    launch stay as judged.
  - Boards are keys on `train_weekly_standings.board` (CHECK `ck_train_weekly_standings_board`,
    `LeaderboardBoardKind`, `_BOARD_SPECS` in `train_leaderboard.py`); the Score % board qualifies at
    `BLUNDER_CHECK_SCORE_QUALIFY_MIN_WINDOWS = 18`.
  - Frontend: `TrainModeSettings` renders one card per mode (`TrainModeLauncherRow`, slider, "Why and
    how it works"), `BlunderCheckNotice` is the launch notice, `TrainLeaderboardCard` has a mode switch
    remembered in the browser, `TrainTeaserCards` holds the locked Threat Check card with Spike
    (`wall-1000`) and says to turn it into a live card in this change.
- **Rules on first start today**: Blunder Check's four steps (`blunderCheckIntroSteps` in
  `lib/trainBotCopy.ts`) are spoken by the session's randomly drawn host, on the first sequence of a user
  who never finished a session. Threat Check has no intro, only the start card's sentence.
- **Usage**: Blunder Check ran about 20 sessions a day on prod, 44 users in the week before 2026-12-11.
  8 users have the beta flag.
- **Open from the 273 review** (`phases/273-threat-check-mvp/SUMMARY.md`): grader findings G1 to G3; an
  arrow's own-line search runs inside the request transaction with the trainer lock held; a reload after
  a window ended loses its solution; threat-arrow request errors reach Sentry; a session prepared before
  a game's deletion keeps its window. 273's AC-14 (arrow input on a real phone) is still the owner's.

## Decisions

D-01 to D-09 are the owner's, settled in the discuss of 2026-12-11 and carried from the seed's "Phase 2"
section (P2-1 to P2-9), where the reasoning is. D-10 is the owner's deferral at the 273 close. D-11
onward are implementation decisions by Claude; the owner agreed to all of them as written on 2026-12-11
("agreed on all").

### Working mode (owner, 2026-12-11)

The phase is implemented autonomously, in a new session. Nothing is asked along the way: every decision
that comes up is taken by Claude with its reason and collected, numbered, in `UAT.md` under "Decisions
and questions for the owner", and the owner answers them in one human UAT at the end. That covers the
owner's legs too: the rule-round sheet of D-10 is prepared with Claude's own labels as a proposal, the
rules go live in the registry on that proposal, and the owner confirms or corrects the sheet at the UAT;
the same for Spike's steps and example boards (AC-13) and the Score % verdict (AC-12). The phase is not
merged before that UAT: the close stops at the owner spot-check with everything else done. No deploy, no
prod writes (`fill_pool.py` on prod and the real-phone leg stay owner legs), no `bin/reset_db.sh`.

### Owner decisions

- **D-01 One phase, tools first** (P2-1). Inside the phase the rules version and the report button are
  built first, so both are in use during the UAT.
- **D-02 Streak and default size** (P2-2). Phase 251's rule holds: every mode with a size above 0 is
  required on a scheduled day (**superseded by D-30** on 2026-12-14: one finished mode is enough). Threat Check defaults to **6** sequences (owner raised it from 3 on 2026-12-14) for everyone, existing users
  included. A launch notice names the setting. "Never all modes at 0" extends to three modes.
  Costly to reverse: it changes what every streak holder must do from launch day.
- **D-03 Rules version on stored keys** (P2-3). `rules_version` on prepared windows, bumped by hand with
  every rule change. Unserved windows of an older version (pool and prepared sessions) are dropped and
  prepared again. Served history and its points are never regraded. A report stores the version it was
  made against.
- **D-04 No "being prepared" on the first Start** (P2-4). The pool is filled per rating band at deploy,
  and the preparation of a trainer's first session starts when the Train landing loads with the mode on.
- **D-05 Leaderboards** (P2-5). Two boards, Points and Score %, a third mode in the card's switch, medals
  per mode and the 18-sequence minimum on Score %, all as Blunder Check. The Score % of "always No
  threat" and of "always the obvious capture" is measured again. No points are refunded when a report
  turns out right. One-way: published medals cannot be withdrawn.
- **D-06 Settings** (P2-6). `train_settings.threat_check_per_session`, 0 to 18 in steps of 3, on the same
  mode card: slider, then the motivation and the rules under "Why and how it works". A size above the
  prepared session is topped up from the pool. The maximum is confirmed against the measured prod supply
  per band. Users without rated games use the Blunder Check level; no second picker.
- **D-07 Rules by the mode's coach on the first start** (P2-7). Threat Check: a short stepper spoken by
  Spike the Hedgehog with example boards: what a threat is, the biggest one counts, what is not a threat
  (a recapture, a parry), then timer and points. Blunder Check: its four existing steps, spoken by Bruno
  the Badger, content unchanged. Both can be opened again from the card's settings. The hosts inside a
  session stay randomly drawn.
- **D-08 Report a disagreement** (P2-8). A button on the solution, per question, with three one-tap
  reasons ("Not a real threat", "A threat was missed", "My answer should count") and an optional
  comment, stored in its own table (`threat_check_reports`, one per user and question, with the rules
  version), not in `feedback`. A triage script regrades each reported position under the current rules,
  drops what a later rule already fixed and writes the rest in the
  `reports/threat-check/rule-candidates-*.md` format.
- **D-09 Unchanged** (P2-9). The Threats beta tab goes and the teaser card becomes the live mode card.
  Threat arrows on the analysis board (273 D-68) stay beta. No cooldown against Blunder Check. The
  real-phone leg (273 AC-14) is done before the launch.
- **D-10 Grader findings G1 to G3 are settled here** (owner at the 273 close: "defer G1-G3"), as rule
  round 5 behind the rules version, each measured against the labels before it is switched on:
  - G1, equal-valued lines: the key must not depend on which of several equal lines the material search
    returns first, and must be the same with colours swapped.
  - G2, the deeper confirmation's node cap: a cap hit is surfaced, not silently read as "not won back".
  - G3, a mate sets a tier: next to a mate, slower forced wins are not full key moves.
  The owner labels the sheet of changed keys, as in rounds 2 to 4.

### Implementation decisions (Claude, overridable)

Rules version and reports:

- **D-11 `THREAT_RULES_VERSION`** is a constant in `threat_check_rules.py`, stored as
  `threat_check_windows.rules_version` (SMALLINT, existing rows read 1, the D-73 rules). A test
  fingerprints the rule registry (`GraderRules` defaults and the thresholds) and fails when the
  fingerprint changes without a version bump, so "bumped by hand" cannot be forgotten.
- **D-12 Stale keys are filtered at read and deleted lazily.** Own and pool reads take only windows of
  the current version. A prepared session holding an older window is dropped when the trainer's landing
  loads or at Start, and prepared again. The prep task deletes unserved older windows as it runs. An
  open session is played to its end on the key it was served with. No deploy step is needed for this;
  the pool refill of D-17 is the deploy step.
- **D-13 Report storage**: `threat_check_reports` (`id`, `user_id` FK CASCADE, `session_window_id` FK
  CASCADE, `question_idx`, `reason` TEXT + CHECK in `not_a_threat`, `threat_missed`,
  `answer_should_count`, `comment` TEXT NULL up to 500 characters, `rules_version`, `created_at`,
  UNIQUE on user, session window and question). A second report on the same question replaces the
  first. `POST /threat-check/sessions/{id}/windows/{position}/reports`, refused with 409 until the
  window has ended. The row is the record: no Umami event, no Sentry event. Deleting the account deletes
  the reports (the comment is the user's text).
- **D-14 Triage script** `scripts/threat_check/triage_reports.py --db dev|prod`: read-only on the
  database. It regrades each reported position with the real engine under the current rules and sorts
  it: fixed (`not_a_threat` and the shown threat left the key; `answer_should_count` and the arrow now
  scores; any reason where the verdict changed), still open (the rest, written as a rule-candidates
  sheet with the reason, the comment and the reported version), and a count per reason.

Sessions, size and streak:

- **D-15 A session gets a day and an expiry**, as Blunder Check: `threat_check_sessions.session_date`
  and `expires_on`, set when a session is opened (a prepared session has neither). An open session of an
  expired day is closed like a Blunder Check one; its unstarted windows go back to the trainer's stock.
- **D-16 The size is applied when a session opens and on a settings change.** A prepared session is
  trimmed to the size (surplus windows stay prepared for the next one) or topped up from own leftovers
  and the pool. The preparation after a finish builds the trainer's current size. A size change while a
  session is open follows 251 D-06 (shorten, complete when at or below the windows done, extend unless
  already complete, close at 0; a completed session never reopens). The slider saves on release.
- **D-17 Pool supply is an operator script plus the existing refill.**
  `scripts/threat_check/fill_pool.py` fills every rating band to a target stock and is run by the owner
  after the deploy, from the main checkout over the prod tunnel with a local engine, dry run first (prod
  CPU stays free; it writes prod data, so it gets the higher-effort review). The band grid, the target
  per band and the slider maximum come from a measurement of prod's candidate blunders per band (AC-11).
  A trainer who used up a band still triggers the in-app refill.
- **D-18 The landing prepares the first session.** `GET /train/progress` schedules a preparation when
  the mode is on and the trainer has neither a prepared nor an open session (idempotent under the
  trainer lock). If a Start still finds nothing, the start card keeps the "being prepared" line and
  starts by itself when the session is ready.
- **D-19 Streak rule for three modes** (its rule part **superseded by D-30**; the notice part holds).
  `day_is_complete` takes a third pair (`tc_done`, `tc_size`); a
  mode at 0 is not part of the day and at least one mode must be done. `threat_check_streak_from` is the
  user's local launch day, stamped by the migration for existing rows: earlier days are judged without
  Threat Check. `threat_check_notice_from` drives the launch notice (existing non-guest rows only, gone
  after a dismissal, a finished Threat Check session, a size change, or `THREAT_CHECK_NOTICE_DAYS` = 14).
  The reminder and the nav badge follow the same "every required mode" rule; the badge is the sum of the
  three pending counts. Threat Check is always required when it is on: its supply is the prepared
  session, the own leftovers and the pool, and a mode without supply is a defect to fix, not a day to
  excuse.
- **D-20 Schema.** `threat_check_per_session` SMALLINT NOT NULL DEFAULT 6, CHECK 0 to 18; steps of 3 are
  enforced in the request schema, not in the table. `ck_train_settings_some_mode_on` becomes a
  three-way OR. Board keys `threat_check_points` and `threat_check_score` join the board CHECK and
  `LeaderboardBoardKind`. One migration for settings and boards, one for `rules_version` and the report
  table (built first, D-01).
- **D-21 Launch for everyone in one release**, guests included, as 251 D-18: `current_beta_user` leaves
  the session routes and guests are allowed as on the Blunder Check routes. Guests play foreign windows
  from the pool and do not appear on boards. `GET /threat-check/position-threats` keeps the beta gate
  (D-09). A user without rated games and without a stored level gets Blunder Check's level step once
  before the first Threat Check start; it writes `blunder_check_level`.

The drill and the page:

- **D-22 The arrow's own-line search leaves the request transaction.** An answer claims its question in
  a short transaction, searches with no connection held, and writes the grade in a second one. A second
  answer during the search still gets 409 (the claim stands), and a claimed answer whose grading never
  finished is graded on the next read. The trainer lock is held only for the two short transactions.
- **D-23 A window's solution survives a reload**: after a reload the drill opens the solution of the
  last ended window when its Next was never pressed, as Blunder Check does.
- **D-24 Threat-arrow request errors stay out of Sentry** where they are expected (the 409 during a
  question, a 422 on a position the grader refuses, a 503 without an engine) and are not refetched on
  focus.
- **D-25 A window whose game is gone is skipped at Start** and replaced from the stock or the pool.
- **D-26 One rules stepper for both modes**: a shared component that takes the coach, the steps and an
  optional board per step. It opens before the first sequence of a user who never finished a session in
  that mode, and from a "Rules" entry under "Why and how it works" on the card. Blunder Check's steps
  move out of the drill's host bubble into it, text unchanged. Threat Check's example boards are static
  positions with arrows, picked from the fixture and the overlay review.
- **D-27 The landing has three mode cards and one teaser.** Threat Check's card sits after Blunder
  Check with Spike's bubble; the "???" teaser stays. The feature-discovery dot gets a `threat-check`
  step. The score screens hand off to the next pending mode in the order Puzzles, Blunder Check, Threat
  Check. `/train/threat-check` stays the drill's route; the tab and the non-beta redirect go.
- **D-28 Leaderboard details as Blunder Check**: a window counts for the week once it has ended; ties by
  count then name; the lifetime medal tally is per mode; the weekly medal dialog shows all of a user's
  medals; the end screen links to the Threat Check boards.
- **D-29 On the solution an arrow's colour says what the move is, not its grade** (owner, 2026-12-14).
  Every threat is red, a caught one too (it was green). A smaller threat (273 D-70) is red and thin,
  as opaque as the threat: on the solution translucency already means "an equally big threat that is
  not the lit chip" (273 D-66), so size goes by width and opacity keeps meaning "lit". The smaller
  threats are named ("Smaller threat: Bxd4.", capped like "Also a threat") and drawn even when the
  arrow missed them; they light with the threat chip. A drawn arrow that is no threat stays grey
  (273 D-43). The grade lives in the score chip (now partial yellow for a smaller threat's +1), the
  move chip's mark and the chip label; the drill's grade flash keeps green/yellow/red. The analysis
  board and the rules example draw smaller threats the same thin red (they were translucent / yellow).

### Late decision (owner, 2026-12-14, after the close up to the spot-check)

Settled in an `/explore` session on this branch. The owner chose to fold it into this phase so that no
user ever sees "all three modes required".

- **D-30 One finished mode completes the day** (reverses 251 D-02 and this phase's D-02/D-19 rule).
  With three modes at 6, a default day was 18 items; on prod, between 2026-11-20 and 2026-12-14,
  100 of 527 two-mode user-days (19%, 46 users) had only one mode done and did not count (by
  current sizes, so approximate). Only about 5 users had ever set a mode to 0. The most active users
  raise their sizes instead (several at 30 puzzles, 18 Blunder Check).
  - Rule: a scheduled day counts once any one mode has a completed session that day, whatever its
    size. `day_is_complete(puzzles_done, bc_done, tc_done)` is a plain OR; the sizes and the
    `*_streak_from` launch days leave the rule (the columns stay, unread; dropping them is out of
    scope). "Never all modes at 0" holds. Settled days stay frozen: no streak lost under the old
    rule is restored (owner accepted). Unsettled days are judged by the new rule, which only helps.
  - The eager credit (`apply_day_completion`) credits a day only on its FIRST completed session, and
    the settings PUT calls it only when a resize completed a session (found by the D-30 review:
    `streak_credited_on` holds one date, so later sessions of an already credited day, and any PUT
    after the key had moved, minted extra freezes).
  - Nav badge (owner's idea): the count of the remaining items stays and turns **grey** once the day
    is complete, red while it is open; it disappears only when every mode is done. The mode cards'
    count badges follow the same colours (Claude, overridable: a red chip under a grey nav badge
    would contradict it). Colours are `TRAIN_NAV_BADGE_DUE_CLASS` / `TRAIN_NAV_BADGE_DONE_CLASS`.
  - Defaults settled by Claude (overridable): the reminder push stops once any mode is done (it asks
    the same `day_complete_on`); the flame lights on the day's first finished session; the score
    screens keep offering the next open mode ("Continue with ...", neutral copy); the streak
    explainer reads "A day counts when you finish a session in any of your modes"; the launch notice
    announces the rule ("Your streak now needs just one finished mode a day").

## Order of work

1. Migration A (`rules_version`, `threat_check_reports`), the version filter, the report endpoint and
   button, the triage script (D-11 to D-14).
2. Rule round 5: G1 to G3 as switches, measured, the owner's sheet, version 2 (D-10).
3. The search outside the transaction and the carried-over fixes (D-22 to D-25).
4. Migration B and the backend integration: size, session day and expiry, resize, streak, reminder,
   progress and pending counts (D-15, D-16, D-19, D-20).
5. Leaderboards and medals (D-05, D-28).
6. The page: live card, stepper for both modes, launch notice, tab and beta gate removal, guests, level
   step (D-21, D-26, D-27).
7. Supply: the prod measurement, `fill_pool.py`, the landing-load preparation, the Score % measurement
   (D-17, D-18, AC-11, AC-12).
8. Browser UAT, the owner's phone leg and spot-checks, review, close.

The phase spans sessions: progress and decisions go into `PLAN.md` in this folder before a `/clear`.

## Acceptance criteria

Each is an observable outcome with its test or named manual check.

- **AC-1 Rules version.** A window is stored with the current version; own and pool reads skip older
  versions; a prepared session with an older window is dropped and prepared again; an open session keeps
  its key; served points are unchanged by a version bump. Changing a rule constant without bumping the
  version fails a test. Tests: repository and service tests, the fingerprint test.
- **AC-2 Report.** After a window has ended a user can report a question with one of three reasons and
  an optional comment; the row holds the user, the served question, the reason, the comment and the
  rules version; a second report replaces the first; before the window ended, for another user's window
  and with an unknown reason the API refuses. Tests: API tests, a component test on the solution.
- **AC-3 Triage.** On seeded reports the script marks as fixed a `not_a_threat` whose move left the key
  and an `answer_should_count` whose arrow now scores, and writes the others as a rule-candidates sheet.
  Test: pytest with a stub grader. Manual check: one run against the dev database after the UAT's
  reports, output in `SUMMARY.md`.
- **AC-4 Rule round 5.** With colours swapped, every fixture entry and every recorded question gets the
  mirrored key under a fresh material search (273 review: 2 of 74 and 4 of 788 differed). A cap hit in
  the deeper confirmation is visible in the result and handled by a stated rule. Next to a mate in 1 no
  slower forced win is a full key move (10 of 913 recorded threat questions today). Tests: a mirror test
  over the fixture, fixture entries for each rule. Manual check: the measurement against the labels and
  the owner's labelled sheet, recorded in `SUMMARY.md`.
- **AC-5 Size and resize.** The size is 0 to 18 in steps of 3, default 6 for existing and new rows; all
  three sizes at 0 are refused by the API and by the table. A session opens with the stored size
  (trimmed or topped up). Each resize case of 251 D-06 behaves as written. Tests: settings API tests,
  service tests per case, a migration test (existing rows read 3, CHECKs reject bad rows, up and down).
- **AC-6 Streak** (rewritten for D-30). A scheduled day counts once any one mode has a finished session:
  each mode alone completes it, nothing done never does, a later finish the same day credits nothing
  more, a leftover session of a mode at 0 still counts, and the launch day no longer changes the rule.
  The lazy walk and the eager credit agree. The reminder does not fire once any mode is done. Tests:
  pure tests on `day_is_complete`, repository tests on both paths, a reminder test; the new tests
  fail with the old rule restored.
- **AC-7 Session day and expiry.** An open session belongs to a local day and expires with it; its
  unstarted windows are served again later, its started ones are not. Tests: service tests with the dev
  clock.
- **AC-8 Leaderboards and medals.** Points and Score % boards exist for Threat Check, rank by the week's
  ended windows, hide guests and opted-out users as the other boards do, qualify Score % at 18
  sequences, finalize weekly into standings and medals under the new keys, and the medal tally is per
  mode. Tests: leaderboard and finalization tests for the two keys, a component test on the card's
  three-way switch.
- **AC-9 Launch for everyone.** A user without the beta flag and a guest can start, play and finish a
  session through the API; a guest gets foreign windows only and is on no board;
  `position-threats` still refuses a non-beta user. A user without rated games and without a level gets
  the level step once. Tests: API tests, a component test on the start flow.
- **AC-10 No connection during the search.** While an arrow's own line is searched the request holds no
  database connection and no trainer lock; a second answer during the search gets 409; a claimed answer
  whose grading was interrupted is graded on the next read. Tests: the 273 overtaking test still passes,
  a test that reads the pool's checked-out connections during a slow stub search, a test that kills the
  grading between claim and write.
- **AC-11 Supply.** A report in `reports/threat-check/` gives prod's candidate blunders per rating band,
  the band grid, the target stock per band and the slider maximum they support. After `fill_pool.py` on
  dev, a trainer at every level of the grid starts a session of the maximum size without "being
  prepared". Loading the landing with the mode on prepares a first session without a Start. Tests:
  script test with a stub grader, service test on the landing-load preparation. Manual check: the dev
  run; the prod run is an owner leg in `UAT.md`.
- **AC-12 Score % cannot be gamed cheaply.** The Score % of "always No threat" and of "always the most
  valuable capture" over the recorded questions under the final rules is in `SUMMARY.md`, with the
  owner's verdict that the board is worth publishing. Manual check: script output.
- **AC-13 Rules stepper.** A user who never finished a Threat Check session sees Spike's stepper before
  the first sequence, once; a user who never finished a Blunder Check session sees Bruno's with the four
  existing texts; both open again from the card; the drill's host bubble no longer carries the intro.
  Tests: component tests. Manual check: the owner reads Spike's steps and example boards (copy and
  positions are judgement outputs).
- **AC-14 The page.** In the running app: three mode cards with their coaches, Threat Check's row in
  each state of 251 D-09 (pending, in progress, done, off), the slider with its minimum when it is the
  last mode on, the launch notice for an existing user and not for a new one, the nav badge as the sum
  of three (red while the day is open, grey once one mode is done, D-30, also the cards' count badges), the hand-off between modes on the score screens, no Threats tab, the leaderboard's third
  mode. Manual check: browser UAT by Claude on desktop and at the usable phone and fold sizes of
  `frontend/CLAUDE.md`, screenshots in `temp/threat-check-uat/`, `docs/mobile-foldable-layout.md`
  updated.
- **AC-15 The carried-over fixes.** A reload after a window ended shows that window's solution; an
  expected threat-arrow error creates no Sentry event and no refetch on focus; a window whose game was
  deleted is not served from a prepared session. Tests: component and hook tests, a service test.
- **AC-16 A whole day, end to end.** With the dev clock: a user with all three modes on plays puzzles,
  Blunder Check and Threat Check, the streak ticks after the first (D-30; it was the third before), the boards show the Threat Check
  points, the next session is prepared, and a report made on the way is in the table. Manual check:
  browser UAT by Claude.
- **AC-17 Arrow input on a real phone** (273 AC-14). Owner leg, done before the release that launches
  the mode; recorded in `UAT.md`.

## Deferred

- Level 2, the player's own ideas (seed D10).
- The TypeScript port of the grader and the routine game (SEED-261204-eji). G1's rule for ties is
  written so a port with another move order gives the same key.
- A cooldown or an exclusion against stretches seen in Blunder Check (273 D-08).
- Ordering windows by difficulty with `game_flaws.maia_best_reply_prob`.
- A "Train this" link from the Library's threat-blindness stat.
- A worker-fleet job type for preparation: only if prod CPU becomes a problem.
- Refunding points for a report that turns out right (D-05).
- Threat arrows on the analysis board for everyone (D-09).
- Whether the drill builds the unprompted habit: read later from trainers' threat-blindness stat.

## Open, answered inside the phase

- The slider maximum of 18 and the band grid, against prod's supply (AC-11).
- G1's rule: test every equal-valued line, or fix a colour-symmetric order. Decided by the measurement
  against the labels (AC-4).
- The layout of four cards on the landing at the phone and fold sizes; a sketch goes to the owner if
  the three-card row does not fit as the two-card row did.

## Related

- Seed: `.planning/seeds/SEED-261204-z0n-threat-check-training.md` ("Phase 2" and "Carried over from the
  Phase 273 close review").
- Phase 273: `.planning/phases/273-threat-check-mvp/` (`CONTEXT.md` D-01 to D-73, `SUMMARY.md`,
  `UAT.md`, `overlay-review.md`).
- Phase 251 context (see the top) and Phase 255 (the feature-discovery dot).
- Code: `app/services/threat_check_rules.py`, `threat_check_service.py`, `threat_check_prep.py`,
  `threat_grader.py`, `threat_material.py`, `app/repositories/threat_check_repository.py`,
  `app/routers/threat_check.py`, `app/models/threat_check.py`, `app/models/train_settings.py`,
  `app/services/train_scheduler.py`, `train_settings_service.py`, `train_leaderboard.py`,
  `train_reminder_service.py`, `app/repositories/train_repository.py`,
  `app/services/blunder_check_service.py` (`resize_for_settings`),
  `frontend/src/components/train/` (`TrainModeSettings`, `TrainModeLauncherRow`, `TrainTeaserCards`,
  `BlunderCheckNotice`, `TrainLeaderboardCard`, `TrainSubnav`, `threat-check/`),
  `frontend/src/lib/trainBotCopy.ts`, `scripts/threat_check/`.
