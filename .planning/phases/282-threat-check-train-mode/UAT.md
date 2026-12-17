# Phase 282 UAT: owner legs, decisions and questions

The phase was implemented autonomously (CONTEXT.md, "Working mode"). This file collects everything the
owner answers in one human UAT before the merge. Claude's recommendation stands unless the owner says
otherwise. Merged on the owner's word on 2026-12-17; released the same day (#557), L-3 done. Still open is
the Score % re-check of L-4 (two weeks after the launch).

## Owner legs

Step 9 (the better move, 2026-12-15) added Q-65 to Q-79 and changed two lines of L-2 and the numbers of L-4.

Six legs: the rule sheets (L-6 and L-1, both done), Spike's steps (L-2), the prod pool fill (L-3), the Score % verdict
(L-4) and the phone check (L-5).

### L-6 Rule round 6: label the sheet (D-45, D-46). Done (owner, 2026-12-17)

The seven entries that needed an eye are labelled: six `ok`, entry 2 `drop gxh4`, which became D-48. The sheet's
last section lists the 12 questions D-48 changes; a label is only needed where the owner disagrees. Closest to
the bar: exf3 in `seed-79` (0.061, out) and dxe5 in `anchor-1596259-30-lead2` (0.057, in, as labelled). Nxe5 in
entry 25 leaves although entry 25 was `ok`: it costs 0.12 (the owner accepted that before the build). What the owner was asked:

`reports/threat-check/rule-candidates-2026-12-17-round6.md`: all 25 recorded keys the round changes, each
with a proposal (`ok` on all) and an empty `Label:` line. Seven need your eye: 2, 3, 16, 20, 22, 24, 25.

### L-1 Rule round 5: label the sheet (D-10, AC-4). Done (owner, 2026-12-17)

Nine entries labelled, the five below among them. All `ok`, except G1 entry 5 (`threat g5`) and G1 entry 10
(`drop g5`), which became D-46 and D-45. G3 stands: next to a forced mate a capture that pays is a smaller
threat. Left for a later round: dxc4 in G1 entry 1 is mostly a trade (the engine gives it 0.06). What the
owner was asked:

`reports/threat-check/rule-candidates-2026-12-11-round5.md`: every recorded key the round changes (11
for G1, 22 for G3, none for G2), each with a `Proposed (Claude):` line and an empty `Label:` line. The
rules are on in the registry (rules version 2) on that proposal. 28 of the 33 proposals are a plain
`ok`. The five that need your eye:

- G1 entry 10 (`anchor-1103236-24-lead1`): `drop g5`. The one change I would not defend (see Q-13).
- G1 entry 3 (`seed-1416`): Bxc3 leaves as a trade in front of Nxc2's pawn; arguable, since the old
  line took a2, which Bxc3 unguards.
- G3 entries 11, 17 and 19: a capture that pays (a pawn, a whole rook, the exchange) next to a mate in
  2 or more becomes a smaller threat (see Q-12).

Also visible on the sheet without being a round 5 change: G1 entry 5, where g5 wins a pinned knight
outright and reads as a delay of Bxf6+ (Q-14).

### L-2 Spike's rules steps and example boards (D-26, AC-13). Done: text approved (owner, 2026-12-17)

Source: `frontend/src/lib/trainRules.ts`. Shown before a first Threat Check session and behind "Rules,
step by step" on the card. Each board is a position of the grader fixture, so the example is graded
exactly as the step says. My best version, for your edit:

0. New first step (D-36, 2026-12-16), so the steps below are 2 to 5 on screen: "Many blunders are missed
   threats, so this drill makes one question a habit: 'What does that move threaten?'" Board: the next
   step's position without the arrow. Caption "White has just played a3." Bruno's new first step: "Strong
   players avoid blunders by checking every move before they play it, and this drill makes that a habit."
   Board: the fool's mate, 2.g4 marked as the blunder. Caption "One unchecked move, g4, and Qh4 is mate."
1. "A threat is what your opponent would do if you passed your move: win material or give mate. Here
   the pawn has just stepped up to your bishop. You answer by drawing the threat as an arrow, from the
   pawn to the bishop." Board: a Nimzo-Indian after a3 (you are Black), red arrow a3 to b4. Caption
   "The threat: the pawn takes the bishop."
2. "Sometimes there is more than one threat. Then the biggest one is the answer. Here the pawn can take
   your bishop or your pawn, and the bishop is worth more. An arrow on the smaller threat still earns a
   part of the points." Board: Black's e5 pawn forks d4 and the bishop on f4 (you are White), red arrow
   e5 to f4, thin red e5 to d4. Caption "Thick: the biggest threat. Thin: a smaller one." (was "Thick red:
   ... Thin red: ...", shortened on 2026-12-16 to stay on one line on a 375px phone).
3. "Not every capture is a threat. If you can simply take back, it is a trade, and a move that only
   saves a piece you attack is a parry. When your opponent threatens nothing, press No threat." Board:
   the Queen's Gambit after c4 (you are Black), grey arrow c4 to d5. Caption "No threat: if the pawn
   takes, you take back."
4. "You have 12 seconds for each question. The biggest threat earns 3 points, a smaller one 1, and a
   correct No threat 1. A wrong answer ends the sequence. If you reach its last question, find a good
   move there for 1 more point." The numbers come from the generated constants, not from the text. The
   last sentence is new with the better-move step (D-33), as is the line in the card's rules: "After
   the last question you play a good move yourself, without a clock, for 1 more point."

Things to judge: whether step 3 carries too much (trade and parry in one step); whether the example in
step 2 should be a fork of two pieces instead of piece and pawn; whether five steps is the right length.

### L-3 Fill the pool on prod (D-17, AC-11). Done (2026-12-17)

Run right after the deploy of #557 as two processes (600 to 1600 and 1600 to 2600, `--workers 4` each): 1,200
windows stored, 60 in each of the 20 cells, 0 failed searches, both exit 0, 51 minutes. The thin cells took
longest (800 to 900: 51 rounds). Checked on prod afterwards: 1,200 pool windows, all of rules version 5. Logs:
`temp/threat-check/fill-pool-prod-{low,high}.log`. The instructions, for the refill after a rules bump:

After the deploy and its migrations, from the main checkout at the deployed commit (the script grades
with the local rules and stamps the windows with the local rules version, Q-45). It needs a local
Stockfish, as the dev backend does. Terminal 1:

```bash
bin/prod_db_tunnel.sh watch
```

Terminal 2. First make sure the checkout is what prod runs: the script refuses `--db prod --execute`
when `app/` has uncommitted changes or differs from `origin/production`, and when the database
already holds windows of a newer rules version (exit 4, with the reason). `--skip-deployed-check`
overrides the first two; do not use it unless you know why.

```bash
git fetch origin production
git status --short app/          # expect nothing
```

The dry run first (read-only connection, no engine, a minute or two):

```bash
uv run python scripts/threat_check/fill_pool.py --db prod
```

Expected: a banner with `localhost:15432/flawchess`, rules version 5 and the checkout's commit
without `-dirty`; 20 cells with stock 0/60 (or what the app's own refill stored in the meantime),
candidates in every cell, "1200 windows missing", exit 0. Then the real run:

```bash
PYTHONUNBUFFERED=1 uv run python scripts/threat_check/fill_pool.py --db prod --execute --workers 4 \
  --log-file temp/threat-check/fill-pool-prod.log; echo "exit $?"
```

(No `| tee`: it would hide the exit code and stop the log on Ctrl-C. `--log-file` appends every line.)

About 70 minutes (17 windows a minute on dev). For half the time, two terminals with disjoint ranges
instead (Q-48): `--min-elo 600 --max-elo 1600` and `--min-elo 1600 --max-elo 2600`, each with
`--workers 4` (8 connections in total; prod `max_connections` is 50).

What it writes: pool windows with their questions, and rejections (Q-46). Nothing is updated or
deleted, each window is its own transaction; before each batch the cell is counted again, so a
refill of the app at the same time never pushes it over the target. A dropped connection is retried
(up to 7 times, 10 s apart), so a tunnel blip does not end the run. Ctrl-C stops it after the windows
in hand; a re-run of the same command counts the stock again and continues, also after the 02:15 UTC
reboot.

Exit codes: **0** every cell holds the target; **2** some cells stayed short (named in the summary):
run again for those (`--min-elo`, `--max-elo`) and tell me if a cell is given up twice; **3** the
engine failed (every search of a batch failed): check Stockfish, nothing is wrong with the supply;
**4** refused before writing (the reason is printed); **130** stopped with Ctrl-C.

Dev evidence: `reports/threat-check/supply-2026-12-12.md`, "The dev run".

### Rolling the release back (only if it ever comes to that)

Prefer a fix forward. Migration B deletes every Threat Check session (D-32, meant for the beta's), so a
downgrade followed by a new upgrade deletes the real ones played since the launch, and the downgrade
itself drops the sizes, the session days and the Threat Check standings. The pool stays. If it has to be:
dump `threat_check_*`, `train_settings` and `train_weekly_standings` first, and take the line
`DELETE FROM threat_check_sessions` out of migration B before the new upgrade, then restore from the dump.

### L-4 Verdict: is the Score % board worth publishing? (AC-12). Decided: publish (owner, 2026-12-17)

Re-measured under rules version 5 (`reports/threat-check/score-gaming-2026-12-17.md`, 285 dev windows): always No
threat 10.2% / 12.4%, always the most valuable capture 21.1% / 22.6%, a trainer who is right on 60% of the questions
27.9% / 30.6%. The recommendation stands: publish. The first measurement:

`reports/threat-check/score-gaming-2026-12-15.md` (`scripts/threat_check/score_gaming.py --db dev
--engine`, graded with the app's own grader, arrows outside the stored lines searched as the app does).
Recomputed with the better move's point (D-33). Neither strategy has a rule for that move, so both
bounds are given: the point never earned, and always earned where the last question was reached.

| Strategy | Score % on the board (324 dev windows): better move never / always earned | Before D-33 |
|---|---|---|
| Always No threat | 10.3% / 12.8% | 11.5% |
| Always the most valuable capture | 22.8% / 24.5% | 25.5% |
| For scale: right on 60% of the questions | 28.5% / 31.4% | 31.9% |
| 70% | 38.9% / 43.1% | 43.5% |
| 80% | 52.1% / 58.0% | 58.3% |
| 90% | 68.6% / 76.7% | 76.8% |

The extra point lowers the two strategies a little, since both rarely reach the last question (74 and 53
of 324 windows) while its point is on offer in every one.

On the 1,742 recorded questions taken one by one, "always No threat" is right 47% of the time for 23%
of the points and the capture is right 43% of the time for 54% of the points (a threat is worth 3, and
the biggest capture is often it). What brings 54% down to about 24% on the board is the window rule: the first
wrong answer ends the sequence and the points of the questions never reached still count as possible.

My proposal: publish. The better of the two strategies scores what a trainer scores who gets barely
more than half of the questions right, the board needs 18 sequences in the week to qualify, and
"always the most valuable capture" is not free either: finding that capture on every board is half of
what the drill teaches. What I cannot show: how real trainers score. Threat Check has never run on
prod and dev holds only test play, so "25% is the bottom of the board" is an expectation. A check two
weeks after the launch settles it (the weekly aggregates of `threat_check_session_windows`); if the
median trainer sits near 25%, raise the qualifying minimum or hide the board.

**The re-check, due 2026-12-31.** Looked at on 2026-12-17, hours after the release: 4 ended sequences on prod, all the
owner's, so nothing to judge yet. The query (read-only, tested on prod; without the owner and admins; weeks as on the
board, Monday to Sunday UTC; `qualifies` is the board's minimum of 18 sequences):

```sql
WITH w AS (
  SELECT s.user_id, date_trunc('week', s.ended_at AT TIME ZONE 'UTC')::date AS week, count(*) AS n,
         sum(s.points_scored)::numeric AS scored, sum(s.points_possible) AS possible
  FROM threat_check_session_windows s JOIN users u ON u.id = s.user_id
  WHERE s.outcome IS NOT NULL AND s.user_id <> 28 AND NOT u.is_superuser
  GROUP BY 1, 2),
r AS (SELECT *, n >= 18 AS qualifies, 100 * scored / nullif(possible, 0) AS pct FROM w)
SELECT week::text, qualifies, count(*) AS trainers, sum(n) AS sequences,
       round(percentile_cont(0.1) WITHIN GROUP (ORDER BY pct)::numeric, 1) AS p10,
       round(percentile_cont(0.25) WITHIN GROUP (ORDER BY pct)::numeric, 1) AS p25,
       round(percentile_cont(0.5) WITHIN GROUP (ORDER BY pct)::numeric, 1) AS median,
       round(percentile_cont(0.75) WITHIN GROUP (ORDER BY pct)::numeric, 1) AS p75,
       round(100 * sum(scored) / nullif(sum(possible), 0), 1) AS pooled
FROM r GROUP BY 1, 2 ORDER BY 1, 2;
```

Compare the median of the qualifying rows with the best no-skill strategy (always the most valuable capture, 21.1% to
22.6%). Well above it: keep the board. Near 25%: raise the minimum or hide the board. Only a handful of qualifying
trainers: say so and look again later, no verdict.

### L-5 Arrow input on a real phone (AC-17, 273 AC-14). Done: "it's fine" (owner, 2026-12-17)

Before the release that launches the mode, on your phone against the dev or the deployed app: play one
Threat Check session and confirm that (1) a drag from a piece to a square draws the arrow and submits
it, also when it starts near the board's edge, (2) the page does not scroll or pull-to-refresh while
drawing, (3) "No threat" and the report button are reachable with the thumb, (4) the rules stepper
and the end screen fit without horizontal scrolling. Note the result here.

## Decisions and questions for the owner

Each item: what came up, what was decided and why, and what the alternative would be.

### Step 1: rules version and reports

- **Q-1 A report stores the rules version of the key the trainer saw**, i.e. the window's
  `rules_version`, not the version the server runs when the report is sent. Reason: an open session is
  played out on the key it was served with (D-12), so after a bump the two can differ, and the triage
  needs to know which rules produced the key that was disagreed with. Alternative: the server's current
  version (loses that).
- **Q-2 A pool window of older rules that was already served to someone is kept, and its anchor is not
  prepared again for the pool.** Deleting it would cascade into the served history (D-03: never
  regraded, never lost), and the pool's unique index allows one window per anchor. Cost: every rule bump
  retires the pool anchors that were served at least once. Prod has far more candidate blunders than the
  pool uses (AC-11 measures it), so this is accepted. Alternative: a migration that adds the version to
  the unique index, so an anchor can exist once per version.
- **Q-3 Anchor rejections survive a rule bump.** A candidate whose one search did not confirm under
  older rules is not searched again under newer ones. A rule change could in principle confirm some of
  them, but round 5 moves about 1% of keys, and re-searching every rejection on each bump would cost
  far more engine time than it wins. Alternative: clear `threat_check_anchor_rejections` on a bump.
- **Q-4 The fingerprint test covers the registry, not grader code.** It hashes every key-relevant
  constant of `threat_check_rules.py` and every default of `GraderRules`. A change to grader code that
  is not behind a `GraderRules` switch would not trip it. The project's convention (every rule change
  is a switch measured against the labels) covers that, and the comment on `THREAT_RULES_VERSION` says
  so. Alternative: also hash the fixture's keys (trips on every new fixture entry, so it was left out).
- **Q-5 The triage sheet contains trainers' comments and is written under `reports/threat-check/` by
  default**, which is committed to a public repository. The script reads no user id or name, and the
  sheet's header says to read the comments before committing. Recommendation: keep the default (the
  rule-candidates sheets live there), and for a prod run pass `--out temp/threat-check/...` first.
  Alternative: default to the gitignored `temp/`.
- **Q-6 Only a reached question can be reported.** The API answers 404 for a question of the window the
  trainer never got to (its key is not shown on the solution), 409 while the window is open. A blank
  comment is stored as none.
- **Q-7 Copy of the report button (judgement output).** Button "Disagree?" (after sending:
  "Reported"), dialog title "Disagree with move N?", description "Threat Check is new and its answers
  are still being tuned. Your feedback helps improve the threat rules.", reasons as decided
  ("Not a real threat", "The solution missed a threat", "My answer should count"; description and second reason reworded by
  the owner's feedback, 2026-12-17), comment placeholder "What did
  you see?", buttons Cancel / Send (Update when a report exists). No analytics event, also not for
  opening the dialog (D-13: the row is the record).

### Step 2: rule round 5

- **Q-8 G1 is settled as a fixed, colour-symmetric move order, not as "test every equal-valued line"**
  (CONTEXT.md left the choice to the measurement). The owner's labels do not tell the two apart (16 of
  24, 6 of 7, 28 of 43 before and after), the fixed order costs nothing, a position and its mirror image
  now get the same answer by construction (0 of 1,742 questions and 0 of 74 fixture entries differ,
  against 115 and 6 before), and a port with another move generator gets the same lines. What it leaves
  open is Q-13. Alternative: enumerate every equal line and combine them by a rule, a second search
  design with its own sheet.
- **Q-9 Which fixed order.** Four candidates were timed on a quarter of the recorded positions. "Highest
  to-square first, then highest from-square, counted from the back rank of the side that moves first"
  searched 22.2 M nodes against 23.7 M for the old order and hit the node cap in 6 positions against 8;
  the plain ascending order was worse than the old one (25.1 M, 16 caps). So round 5 loses no questions
  to the cap; it gains two.
- **Q-10 The static exchange's tie-break changed without a switch.** `capture_gain` took the first of
  two equal-valued attackers by square order, which is not colour-symmetric either (it matters with two
  queens, one of them in front of a bishop). It now starts from the capturing side's own back rank. No
  switch, because the function is called from eight places and the change moves none of the 1,742
  recorded keys; a unit test pins the two-queens case.
- **Q-11 G2's stated rule: a key move whose deeper confirmation hit the node cap makes the verdict
  incomplete, and the drill asks no question there**, exactly as when the main search hits its cap. The
  move stays in the key and is listed in `ThreatVerdict.unconfirmed`; the analysis board still draws it
  (it draws a capped main search too). Under the new move order no recorded confirmation hits the cap
  (the review's case finishes), so this costs no question today. Alternative: raise the cap for the
  confirmation.
- **Q-12 G3's scope: any forced mate the search finds, at any distance, is above every tier.** AC-4
  asks for it next to a mate in 1 (17 of the 22 changed keys). I applied it to mates in 2 and more as
  well (5 keys): the drill asks for the biggest threat, and a mate is one. A slower forced win there is
  a wrong arrow (2 cases, both a slower road to the same attack). A capture that pays becomes a smaller
  threat, one point and the window goes on (3 cases, the hardest being a free rook next to a back-rank
  mate in 2). Alternative for those three: next to a mate in 2 or more, a paying capture stays a full
  answer. Recommendation: keep the rule as it is; "smaller threat" is the soft outcome and it keeps one
  rule for every mate.
- **Q-13 Known weak spot, not fixed here: the deeper confirmation (D-72) depends on which of several
  equal defences the search returns.** On the sheet's G1 entry 10 the old line (g5 Nh5) lets White win
  the pawn back and the new line (g5 Ne2) does not, so g5 became a key move the engine does not rate.
  The fix is to confirm a search-only win against every equal defence, a change to the search with its
  own measurement. Recommendation: a candidate for rule round 6, noted in the seed at the close; until
  then one doubtful key in 1,742. **Settled by D-45** (2026-12-17): the engine's veto takes such a move out
  whichever defence the search returns.
- **Q-14 Seen on the sheet, older than round 5: a move that wins more can read as a delay of a move that
  takes the same piece sooner** (G1 entry 5: g5 wins the pinned knight, 3, and is the delay of Bxf6+, 2,
  missing the stand-out exemption by 0.008). A trainer who draws g5 gets a wrong arrow. Same
  recommendation: round 6. **Settled by D-46** (2026-12-17).
- **Q-15 The recordings were made again in the new move order** (`material_wins.json.gz` and the
  fixture's `material`). The older variants in `measure_rules.py` and `calibrate.py` now grade on the
  new recording, so their numbers can differ by a key or two from the reports of rounds 2 to 4. The
  recording of the old order is not committed; `record_material.py --generation-order` makes it again
  in two and a half minutes (the sheet's "before" column needs it).
- **Q-16 The bump to rules version 2 retires every stored window that was never served** (D-12), on
  dev and, at the release, on prod: prepared sessions are dropped and prepared again at the next Start
  or landing load, and the pool is refilled by the prep task and by `fill_pool.py` (step 7). Nothing to
  decide; listed so the first minutes after the deploy are no surprise.

### Step 3: search outside the transaction and the carried-over fixes

- **Q-17 A claimed answer is stored on the answer row itself, without a new column** (D-22): the claim
  writes `answer`, `arrow_uci` and the elapsed time and leaves `result` empty; "claimed" is
  `answer IS NOT NULL AND result IS NULL`. The table's rule "answered_at is set exactly when result
  is" stays, so the time the answer came in is rebuilt from `prompted_at + server_elapsed_ms` when the
  grade is written later. Reason: no migration, and no third state for every reader of the table to
  learn. Recommendation: keep.
- **Q-18 A claimed answer found by a reload is graded even when its clock has run out since** (D-22):
  it was sent in time, so it is graded as an arrow by its search, never settled as a timeout. When the
  search fails again it keeps the grade the stored key gives (a wrong arrow or a false alarm), as
  before this phase. Two requests can search the same claimed answer at once (the answering request and
  a reload); the first to write wins and the second leaves the grade alone. Recommendation: keep.
- **Q-19 A gone window with no replacement shortens the session** (D-25): the slot takes an own window
  from the stock first when it was an own slot, a pool window first when it was foreign, and is dropped
  when neither has one. A prepared session with nothing left is deleted and Start answers "being
  prepared" as on a first visit. The alternative (hold Start back until the preparation refills the
  slot) makes the trainer wait about a minute for one window. Only prepared sessions are checked: a
  window of an open session whose game is deleted mid-session is still played (it carries its own
  moves) and only lacks the game link. Recommendation: keep.
- **Q-20 "Next was never pressed" is decided by the server's state, not by a browser flag** (D-23): a
  resume opens the solution of the last ended window while the window after it was never started (the
  drill starts its window as it mounts), and for the last window while the session is not finished.
  So the solution also comes back after a closed tab or on a second device, through Resume. A
  per-tab marker in sessionStorage only removes the click: after a reload, or the browser's back
  button from the Analyze link, the solution opens by itself with the same bot, as Blunder Check does.
  Side effect: a session whose last solution was left open now shows that solution once more before
  its score (before, Resume went straight to the score). Recommendation: keep.
- **Q-21 Expected threat-arrow errors are named by HTTP status** (D-24): 409, 422 and 503 of the
  position-threats request create no Sentry event; every other status still does. The backend keeps
  capturing the engine failure behind a 503 on its side, so an engine outage is still visible in
  Sentry once per failure, from the server. Recommendation: keep.

### Step 4: migration B and the backend integration

- **Q-22 One Threat Check session per session day** (D-15, "as Blunder Check"). A second Start on a
  day whose session is finished returns that session with `completed: true`, and the client shows
  its score. Since the close review this also holds through size 0 and back (Q-59). The MVP's "Play another session" button therefore goes (step 6). A trainer who wants
  more windows raises the size before playing. Recommendation: keep; it is what makes the day rule,
  the Score % board and the size setting mean the same thing in all three modes.
- **Q-23 Start with the mode at 0 answers 409 "Threat Check is switched off"**, and nothing is
  prepared for a mode that is off. Switching it on again prepares on the next landing (step 7).
  Recommendation: keep.
- **Q-24 A prepared session takes the size when it opens, not when the setting changes** (D-16). A
  size change while nothing is open writes only the setting; the prepared session is cut from its
  end or topped up at the next Start. A top-up takes what the own stock and the pool hold, so a
  session can open below the size when both are short (5 of 6 in the test); it is not held back.
  Recommendation: keep.
- **Q-25 A size change that closes the open session prepares the next one**, as a finish does: both
  the "completed" case (size at or below the windows done) and the "off" case (size 0, the session
  becomes `expired`). Recommendation: keep.
- **Q-26 (revised at the close review, see Q-58) A window whose question was on the clock when its
  session closed ends as a timeout.** My first version left such a window without an outcome, so it
  counted nowhere; two reviewers showed that walking away from a doubtful question then kept Score %
  near 100%. Now the question on the clock is settled as a timeout when the session closes (day
  expiry at the next Start, a size change), dated when its clock ran out. A window only opened at its
  Ready gate has no question on the clock and still stays without an outcome (no clock ran, nothing
  was shown but the position before the opponent's move). It is never served again (AC-7).
  Recommendation: keep the revised rule. One consequence (final review): the question is settled when
  the trainer next comes back, so a walk-away of a week that has been finalized by then misses its boards.
- **Q-27 The launch day needs Threat Check** (D-19 as written, same as Phase 251). The migration
  stamps `threat_check_streak_from` with the trainer's local date, so earlier days keep their
  judgement and the deploy day itself needs the third mode. Two consequences for a trainer who
  trains on the deploy day: (a) finished both older modes before the deploy: the streak was
  credited at that finish and is not taken back (the day is settled), but the week caption stops
  counting that day until they also play Threat Check; (b) finishes the second older mode after
  the deploy: no credit until Threat Check is done too. Stamping the day after instead would
  avoid both at the cost of one day on which the new mode does not count. Recommendation: keep as
  decided, and deploy at a quiet hour; say so if you prefer the day-after stamp (one line in the
  migration).
  Since D-30 (one finished mode is the whole day) neither case arises any more. What is left: a mode
  finished on the deploy day before the deploy, as the only one of that day, shows its credit from the
  next day on, when the day is settled.
- **Q-28 The downgrade of migration B rewrites rows the old CHECKs cannot hold** instead of
  failing: Threat Check medal rows are deleted, an `expired` Threat Check session becomes
  `completed`, and a trainer with only Threat Check on gets 6 puzzles back. It is a rollback path
  for a broken deploy, not a supported way back. Recommendation: keep.

### Step 5: leaderboards and medals

- **Q-29 Board copy (judgement output, for your spot-check).** Mode label "Threat Check"; tabs
  "Points" and "Score %"; info popover "Points rewards how many Threat Check sequences you play."
  plus the Blunder Check Score % line unchanged ("Score % is your share of the points on offer
  this week. At equal Score %, more sequences ranks higher."); empty board "No one has played
  Threat Check yet this week. Be the first."; hint "Play a Threat Check sequence to enter this
  week's board."; medal names "Threat Check Points" and "Threat Check Score %"; row icon the
  crosshair of the old Threats tab. Existing Blunder Check copy spells "Blunder check" in running
  text; I wrote "Threat Check" with both capitals everywhere, as the MVP did. Recommendation:
  keep, or tell me which casing you want for both modes.

### Step 6: the page

- **Q-30 A guest gets pool windows only, and a guest's games feed no own windows** (D-21). The
  preparation for own windows needs a full engine pass per game, which guests' games rarely have, and
  a guest's games are purged with the account. The purge now deletes a guest's Threat Check sessions
  too. Recommendation: keep; revisit only if guests with imported games ask for their own sequences.
- **Q-31 A visit of `/train/threat-check` never creates a session.** Only the card's Start (or a
  score screen's Continue) does. A reload or deep link resumes an open session, and with none open it
  returns to Today. Reason: a session counts for the day and the streak, so a bookmark or a browser
  Back must not start one. The Start and the exit replace the history entry, so Back from Today does
  not walk into the drill again. Recommendation: keep.
- **Q-32 Threat Check has no level picker of its own; it reuses Blunder Check's level** (D-16 leaves
  the level shared). A user without a level picks it once on the way into a first Threat Check
  session, on Blunder Check's level step with Threat Check wording ("It sets how strong the players in
  your sequences are. You can change it later in the Blunder Check settings."). Recommendation: keep
  one level for both; a second picker is a second thing to explain.
- **Q-33 Order before a first session: level step, then the rules, then the session.** The same in
  both drills. Blunder Check's four rules texts left its Ready gate and moved into the stepper, so
  the rules are read before the session is composed instead of while its first window waits. A
  resume skips the rules (the session was started past them). Recommendation: keep.
- **Q-34 The landing grid from `lg`: streak and schedule, then the three mode cards and the "???"
  teaser as a 2x2.** The mode cards became direct grid items (`display: contents` on their wrapper),
  so the fourth cell holds the teaser and nothing is left half-empty. Below `lg` one column: streak,
  puzzles, Blunder Check, Threat Check, schedule, teaser. Recommendation: keep; judge it in the
  browser UAT screenshots.
- **Q-35 "Turn on" for Threat Check sets 3 sequences** (the default of D-16), the other two modes 6
  as before. Recommendation: keep.
- **Q-36 The feature-discovery step `threat-check` is the last step of the route and completes on a
  session that actually started**, not on the tap and not on a visit. Last, because the step registry
  is append-only (stored states name steps by id and the order drives the dot); a user who finished
  the route gets the dot on the Train nav item at once, a new user after the Library step. A Start
  that finds no sequences ready leaves the dot. Recommendation: keep.
- **Q-37 Hand-off order and mechanism** (D-27): each score screen offers the first other mode in the
  order Puzzles, Blunder Check, Threat Check that is pending or in progress, e.g. after Threat Check
  with everything owed it says "Continue with Puzzles". From the Threat Check score (on the drill
  route) the tap unlocks audio, returns to Today and starts the mode there. Recommendation: keep.
- **Q-38 The Threat Check end screen** uses the puzzle score screen's layout: points and Score %, a
  list of the sequences with their outcome ("No mistake", "Missed threat", "Wrong arrow", "False
  alarm", "Out of time"), a link to the Threat Check boards, Continue and Done; "Play another
  session" is gone (D-15). The bubble is spoken by a random smart bot, as on the other score
  screens, with one of seven new rationale lines (`THREAT_CHECK_RATIONALES` in `trainBotCopy.ts`).
  Copy for your review, with the card's pitch "Every move your opponent makes wants something. See it
  first: after each of their moves, show me what they threaten.", its motivation "Most blunders are
  not bad plans, they are missed threats: you play your own idea and never ask what the last move was
  for. This drill turns that question into a habit, so in your games you ask it before every move.",
  the four rules lines under "Why and how it works" (`THREAT_CHECK_RULES`), and the launch notice
  "New: Threat Check. After each opponent move, spot what they threaten and draw it as an arrow. It
  now counts toward your streak, and you can set the amount or turn it off in the Threat Check
  settings." Recommendation: read them in the app during the UAT and edit freely.
- **Q-39 Found and fixed: the drill opened only after the progress read came back.** The session
  hook returned a promise from the mutation's success handler (two refetches awaited), which delays
  the caller's own handler. On a slow connection Start would sit on "Opening" for a second request.
  The refresh is now fire-and-forget. Test "waits for the progress response before starting"
  (`ThreatCheckTab.test.tsx`), proven by restoring the awaited version. No decision needed.
- **Q-40 No sequences ready: "Your sequences are being prepared. This takes a minute or two, please
  try again shortly."** with Try again and Back. Step 7 makes this screen start by itself once the
  preparation has finished (D-18). Recommendation: keep the wording.

### Step 7: supply

- **Q-41 The landing preparation runs at most once per trainer in ten minutes, and it reads the open
  session from the table** (D-18). Changed at the close review: the trigger is no longer the progress
  read but its own request (Q-61); the cooldown and the table check stay. `GET /train/progress` is called on every landing load and by the
  nav badge, so "idempotent under the trainer lock" alone would start a preparation run on each call
  for a trainer whose games yield nothing. The cooldown (`LANDING_PREP_COOLDOWN_S`, in-process, lost
  on a restart, which only allows one extra run) caps that. An open but unplayed session reads
  "pending" in the progress, exactly like no session, so the state cannot be used: the check is "an
  open session, or a prepared one of the current rules" in the table. A session prepared under older
  rules does not count, so the landing replaces it before the Start. Recommendation: keep.
- **Q-42 "Starts by itself" is the Start route asked again, not a new endpoint** (D-18). On a Start
  that finds no sequences, the screen keeps "Your sequences are being prepared. This takes a minute or
  two, and your session starts by itself as soon as they are ready." (Back only) and repeats the
  Start every 10 seconds, at most 18 times (3 minutes). After that: "Your sequences are not ready yet.
  Please try again in a few minutes." with Try again and Back. This replaces the wording of Q-40. A
  session that opens by itself is safe because the drill waits at its Ready gate before any clock
  starts. Alternative: a status endpoint to poll; it would save nothing, since the Start is what has
  to happen anyway. Copy is a judgement output: edit freely.
- **Q-43 Grid, target and slider maximum** (D-17, AC-11; report
  `reports/threat-check/supply-2026-12-12.md`). 20 cells of 100 pinned Elo from 600 to 2600, 60
  windows per cell (1,200 in total), slider maximum stays 18. A trainer's band (level ± 150) holds
  three cells' worth, about 180 windows: ten sessions of 18 for someone who plays pool windows only
  (at the ladder's ends the band is cut to one and a half cells, about 90 windows; the in-app refill
  tops it up). Prod has
  2,305,567 candidates and the thinnest cell (800 to 900) supports 47 times the target, so supply is
  not the limit; the target is set by how long the fill takes (about 70 minutes) and by not storing
  windows nobody plays. Alternative: a higher target (120) for twice the time. Recommendation: start
  with 60; `--target 120` tops up later without touching what is stored.
- **Q-44 `fill_pool.py` is a dry run unless `--execute` is given**, and the dry run opens a read-only
  connection (`default_transaction_read_only`), so it cannot write even by a bug. CONTEXT says "dry
  run first"; making it the default means a forgotten flag never writes prod. Recommendation: keep.
- **Q-45 The script grades with the rules of the checkout it runs from** and stamps the windows with
  that checkout's `THREAT_RULES_VERSION`. Run from a branch with other rules it would store keys the
  deployed app serves as current. The banner prints the rules version and the git HEAD, and the
  instruction is: main checkout at the deployed commit. Changed at the close review (D1): with `--db prod --execute` the script
  now refuses (exit 4) a dirty `app/` and an `app/` that differs from `origin/production`, and a
  database that already holds a newer rules version; `--skip-deployed-check` overrides the first two,
  dev is not affected. Recommendation: keep the guard.
- **Q-46 The fill also writes rejections to prod** (`threat_check_anchor_rejections`), not only
  windows: a candidate the search turned down is never searched again by the app. At the measured
  yield of 26% that is about three rejection rows per stored window (about 3,400 rows for the first
  fill). Nothing is updated or deleted. Recommendation: keep; it is what saves prod CPU later.
- **Q-47 One sample per round feeds every cell that is still short.** The first version sampled per
  cell, which on prod would have re-read wide samples for the thin cells; the dev dry run took 67 s
  against 11 s now. A cell is given up after five rounds in a row that stored nothing for it, and the
  run then ends with exit code 2 and names the cell. Recommendation: keep.
- **Q-48 One fill process does about 17 windows a minute whatever `--workers` is.** The grader's
  material search is Python and runs in the script's one process (it took 88% of a core on dev with
  the engines at 17% each). More engines do not help; two processes on disjoint ranges do
  (`--min-elo 600 --max-elo 1600` and `--min-elo 1600 --max-elo 2600` in two terminals share no
  cell, so they cannot collide). Not fixed here: a process pool for the material search is a change
  to the grader's plumbing, out of this phase's scope. Recommendation: accept 70 minutes for a
  one-off, or run two processes.
- **Q-49 The end cells collect clamped ratings.** A window's pinned Elo is clamped to the ladder 600
  to 2600, so the cell 600 to 700 holds everyone below 700 and 2500 to 2600 everyone above 2500. A
  2800 player's blunders are served to a 2550 trainer. This is how the pool has always stored them
  (273), the fill only makes it visible. Recommendation: keep.
- **Q-50 The supply query counts by 50-point rating bins and maps each bin's midpoint to pinned
  Elo.** A cell's count is therefore approximate at its edges. At 47 times the target in the thinnest
  cell the error cannot change the verdict. The committed rows
  (`reports/threat-check/data/supply_rows_prod_2026-12-12.json.gz`) are counts only: platform, time
  control, rating bin, number of candidates and games. Recommendation: fine to keep in the public
  repository; say so if you would rather not.
- **Q-51 Dev can only fill the cells 1200 to 1700** (its games are yours and a few test accounts).
  AC-11's "a trainer at every level of the grid starts a session of the maximum size" is therefore
  shown on dev as: every level from 600 to 2600 draws 18 windows, in band from 1100 to 1700 and
  nearest-first elsewhere. The in-band case for the other cells is covered by the script test with a
  stub grader and is confirmed for real by the prod fill's own summary (leg L-3).

### Step 8: close (browser UAT)

The UAT ran in headless Chrome driven over the DevTools protocol (the Chrome extension's window
could not be resized to the usable sizes). Screenshots, the scenario scripts and the evidence log
(`evidence.log`, one line per check) are in `temp/threat-check-uat/282/` (gitignored).

- **Q-52 Found and fixed: the end screen showed 33% where the Score % board showed 32%.** The session
  result was rounded to one decimal and rounded again by the ring; the board floors. 46 of 140
  points read 33% on the end screen and 32% on the board. The result is floored on the server now,
  like the board and like Blunder Check's result (`192fe743a`, test
  `test_the_session_score_is_floored_like_the_board`, proven by reverting).
- **Q-53 Found and fixed: the rules stepper did not fit a phone.** Back and Next were two full-width
  buttons in one row, so below `sm` the row was twice the screen wide and Next sat off-screen (the
  page scrolled sideways). At 375x553 Next also ended 72px under the bottom bar on every step with a
  board, and the "Rules, step by step" dialog on the card was 8 to 11px taller than the screen at
  375x647, 375x553 and 933x617 without a scroll. Now: Back and Next share the row with the step
  count between them, the example board has three sizes by viewport height (240, 200 and 128px),
  and the dialog is capped to the screen. Measured on every step at the six usable sizes: the
  buttons are on screen without a scroll (`09d9d7c7f`, `e08cf585c`, tests in
  `TrainRulesStepper.test.tsx`, each proven by reverting). This also changes Blunder Check's
  stepper, which had the same row. **For your review:** the 128px board on the smallest screen
  (iPhone SE in Safari) is small but readable (`46-phone-375x553-rules-step-2.jpg`,
  `57-rules-dialog-phone-375x553.jpg`); the alternative is a 152px board and a scroll on two steps.
  Recommendation: keep. **Superseded by D-35 (2026-12-16)**: no dialog and no fixed board sizes any more.
- **Q-54 The drill's host is a random bot, not Spike.** The bubble during the drill, on the solution
  and on the end screen is spoken by a random host picked per sequence (the end screen by a random
  "smart" bot), exactly as in Blunder Check and as Phase 273 built it. Spike is the mode's coach on
  the card and in the rules (D-07, D-26, D-27), which is all CONTEXT.md asks for. A player sees
  Spike explain the rules and then, say, Vix the Fox grade the answers. Recommendation: keep it for
  this release (same as Blunder Check, where Bruno explains and a random host grades); if you want
  the mode's coach to host its drill, that is a small follow-up for both modes at once.
- **Q-55 The launch notice goes away once a Threat Check session is completed**, also without a tap
  on its dismiss button, and it shows only within 14 days of the launch date. Seen in the UAT: it
  showed for an existing user on the first visit and was gone after the first finished session.
  Recommendation: keep.
- **Q-56 An arrow drawn within about 300 ms of the opponent's move is not taken.** The UAT driver
  dragged from a square while the opponent's piece was still sliding onto it and nothing was drawn.
  A human does not start a drag that fast, and the question's clock is already running, so nothing
  is lost but a third of a second. Not changed. Recommendation: leave it; look at it only if it
  shows up on the phone check (L-5).
- **Q-57 End screen at 375x553: the page scrolls 13px**, and the Done button's lower edge sits 2px
  under the bottom bar before the scroll. Everything is reachable. Not changed.

### Step 8: close (independent review)

Five fresh reviewers attacked named claims (migrations, sessions and grading, streak and boards,
the scripts, the frontend). Every finding and what happened to it is in `PLAN.md`, "Review
findings". The decisions in it that are mine:

- **Q-58 A question on the clock when its session closes is a timeout** (B1, two reviewers). See
  Q-26. Recommendation: keep.
- **Q-59 Size 0 and back on the same day continues the day's session** (B1). It used to open a new
  session each time, so the Points board had no daily limit and a hard window could be thrown away
  for a fresh session. The save that switches the mode on now reopens the day's session that size 0
  closed (at first the next Start did, and the card counted a new session until then), at the current size
  (cut or topped up by the 251 D-06 rules; already at or below the windows done: complete, and the
  day is credited). A switched-off session nobody had seen is deleted and a fresh one composed. A
  session switched off on an earlier day stays closed. Blunder Check has the same gap (size 0 then
  N there also opens a second session); I left it unchanged, it is not this phase's code.
  Recommendation: keep; capture the Blunder Check twin as a small follow-up.
- **Q-60 A session finished after local midnight credits its day once** (C3). The day credit is
  shared by all three modes: when the lazy streak walk inside the credit call had already judged the
  session's day (streak +1, one freeze), the credit added a second freeze as a "late completion". It
  now only stamps the day as credited. This changes Blunder Check and puzzles too (a session of
  theirs finished after midnight had the same double freeze). A day judged missed by an EARLIER
  read and completed late still gets its freeze back, as before. Recommendation: keep.
- **Q-61 The landing preparation is its own request** (B2, two reviewers; a deviation from D-18's
  mechanism, not its outcome). D-18 hung it on `GET /train/progress`, which the nav badge reads on
  every page, so every registered user's first page view after a deploy or a rules bump started
  engine searches in the API process, also for users who never open Train. The Train landing now
  sends `POST /threat-check/sessions/prepare` when Today comes on screen and after a settings save;
  the server decides as before (mode on, nothing waiting, cooldown) and answers 204. One preparation
  runs at a time across trainers. Recommendation: keep.
- **Q-62 A session resized on another device is read again, at most three times per visit** (E1).
  A refused finish ("Session has open windows": it was made longer) or a window that is gone (404:
  it was made shorter) used to retry the same request for ever. The host reads the open session and
  plays on from its next window; after three re-reads in one visit it shows the failure with Retry.
  Recommendation: keep.
- **Q-63 The triage counts any changed verdict as "fixed", whatever the direction** (D7; D-14 as
  written). A `not_a_threat` report on a question whose verdict went from threat to unclear is fixed
  in the reporter's sense; one whose "none" became "threat" is not, but counts as fixed too. Two
  edge cases are fixed in the script: a window of the current rules is never "fixed" (a regrade
  under the same rules differs only by engine noise), and a smaller-threat arrow that joined the
  full key is. Recommendation: tighten D-14 in the next rule round to "fixed when the change goes
  the reporter's way"; it only matters once reports pile up.
- **Q-64 Found, not changed, for your call:**
  - A2: windows held by a dormant trainer's prepared session under older rules, and unserved windows
    whose game is gone, are never deleted. Dead rows, a few per trainer. Defer.
  - A3: the launch day (Q-27): a trainer who finished both older modes before the deploy reads
    "incomplete" in the caption and the reminder afterwards. Part of Q-27.
  - A7: settled by D-32 (2026-12-15): 273 did reach prod (#555), so migration B deletes the beta's
    sessions.
  - A8: report ids are BIGSERIAL and the
    rules version has no CHECK. Nits.
  - B3: a rules bump retires pool anchors that were served once (Q-2).
  - B5: a session past its day stays playable until the next Start closes it, as in Blunder Check.
    Its double credit was C3 (Q-60).
  - B9: the beta threat arrows (`position-threats`, Phase 273) hold a DB connection during their
    search and their 503 reaches Sentry. Beta only, not this phase's code. Defer.
  - C2: under a sparse schedule, modes finished on different days of one session window read "done"
    on the landing while the streak records a miss. Inherited from Phase 251.
  - C5: the landing's pending count ignores a short supply (D-19: missing supply is a defect).
  - E2: a failed settings save does not roll the card back (from Phase 251).
  - E8: the rules stepper's button row splits at `sm` like the shared CTA class; the report reasons
    are plain buttons like the existing chips.

### Step 9: the better move and the Reply step (D-33, D-34, 2026-12-15)

Server:

- **Q-65 A window without a stored best move has no step.** `best_move_uci` is NULL when the analysis
  has no best move or when the best move IS the game's blunder (1 of 325 dev windows, already played).
  Unserved windows like that are deleted by migration C and never prepared again; a served one keeps
  today's solution, with Game chip and game-move line on the last question. An anchor skipped for this
  is not rejected for good: a repaired analysis can make it usable. Recommendation: keep.
- **Q-66 Migration C adds the point to open and prepared sessions.** They are played with the new step, so
  the point has to be on offer there. Finished sessions keep their points. On prod this touches nothing,
  since migration B deletes the beta's sessions first. Recommendation: keep.
- **Q-67 While the step is waiting, nothing else about the sequence is told.** The session response shows
  it as still being played (no outcome, no possible points), and solution and report are refused (409).
  The answer to the last question does carry the threats and the best move, as in Blunder Check: the
  browser needs the best move to grade on the spot. A trainer who reads network traffic could cheat for
  one point. Recommendation: keep.
- **Q-68 A closed session drops the step.** When the day is over or a smaller size cut the session, the
  solution says "You played no move here" and the point counts as possible, as for unreached questions.
  Switching the mode off and on the same day continues the session, so the step is offered again and its
  solution stays hidden until then (the review found that it was shown, for a free point). A session left
  open overnight can still be played out until the next Start, as for answers (Q-60, Q-64 B5); a better
  move played then counts for the day the sequence ended. Recommendation: keep.
- **Q-69 The game's blunder never goes out with the task.** In 7 of 325 dev windows it is the engine's second
  choice and would have been in the list of server-graded moves. It is left out; the server still grades
  it as wrong. Blunder Check needs no such filter: it names the blunder before its step.

Drill:

- **Q-70 All threats are drawn, without a cap** (dev: at most 4), the smaller ones thin. The prompt names
  the last answer first ("You missed the threat in red."), then "Now find a good move." Every threat
  arrow goes when the trainer moves, since it belongs to the old position.
- **Q-71 A wrong move reads "That's not a good move."** Blunder Check says "either", which refers to the
  blunder it has just named. Here no bad move was named.
- **Q-72 A move that could not be sent stays on the board with Retry.** Only a refusal (played on another
  device, session closed) reads the sequence again. If the server had counted a move whose answer was
  lost, the retry is refused and the solution opens with the counted move. Blunder Check shows its error
  screen in both cases; unchanged.

Solution:

- **Q-73 An inaccuracy is marked `~` although it earns the full point.** D-33 gives a decent move the point;
  the mark says that a better one was there. Alternative: `✓`.
- **Q-74 Reply without a played move opens on Game**, as Blunder Check does, and has no mark.
- **Q-75 No faint "also good" arrows on Reply.** Blunder Check draws them. The Threat Check solution does not
  carry the moves, and D-34 allows one new field. Alternative: send them too, a small change.
- **Q-76 A replayed blunder is badged as the blunder it is**, and its arrow has the blunder's red. That is
  the one red arrow Reply can show; it is Blunder Check's grade colour, not a threat. Recommendation:
  keep, unless it reads as a threat to you.
- **Q-77 The Best chip of an earlier question has its first move only.** The server stores no line for it;
  the live engine continues it on the board after a moment.
- **Q-78 Reply's engine lines are searched first, up to 1.5 s each**, whichever step is on screen, and the
  board's engine waits for them. The eval bar of a question opened in those first seconds stays empty
  until then; the threat lines themselves come from the server at once.
- **Q-79 On the smallest phones the step chips can need a second row** (five questions plus Reply at 416x569;
  the Reply chip, which is selected, then sits below the fold until you scroll). Alternative: shorter
  labels, for example without the "M". Recommendation: keep, sequences with five questions are the
  longest ones.

### The rules on the drills' layout (D-35, 2026-12-16)

- **Q-80 The rules opened from a card are a page, not a dialog.** You left that open. The dialog was what
  kept the boards small. The page also makes the phone's Back button close the rules. Recommendation: keep.
- **Q-81 On the smallest phone (375x553) Spike's board is 173px**, because his longest step (the second
  since D-36) is nine lines long there and every step keeps the same board size; Bruno's board is 245px
  (269px before D-36's copy edits). Cutting "Sequences come from real games, about half from your own
  blunders." (reworded at your request on 2026-12-16) from that step would give about 48px back.
  Recommendation: keep the sentence (it also matches Bruno's second step), unless you find the board too
  small on L-5.

**Findings of the D-35 review (2026-12-16), fixed.** The review found nothing in the rules change and four
older problems on this branch. Each was reproduced by a test that failed before its fix.

1. Threat Check switched off on another device during the better-move step left "Failed to load the solution"
   with a Retry that answered 409 every time. The session is read again now: closed, it ends on its score;
   still open, the sequence is played on. `ThreatCheckTab.test.tsx` (two tests), and in headless Chrome on
   session 44: move 409, solution 409, end screen; switched on again, the step is back
   (`temp/threat-check-uat/282/f1b.mjs`, screenshot 98).
2. A smaller size that completes a session of an earlier day asked for a credit of today. It credits the
   session's day now, as a finish does, in Threat Check and Blunder Check.
   `test_a_resize_credits_the_day_of_the_session_it_completes`,
   `test_resize_credits_the_day_of_the_session_it_completes`.
3. One save that completes a session of both modes credited nothing. The credit counts the
   sessions this save completed now. `test_one_save_that_completes_two_sessions_credits_the_day_once`.
   My first fix credited after each resize; its review found that this could judge an earlier day as missed
   just before the same save completed it (the streak was reset). Both resizes run first now, then the days
   are credited in date order. `test_one_save_credits_an_earlier_day_before_a_later_one`.
   The next review found that the first credit's walk could judge both days, and the second then added a
   freeze. `test_one_save_credits_two_past_days_once_each`. Then checked against an independent day-by-day
   calculation: 930 combinations of schedule, today and two finished days, all equal (74 wrong before).
4. A settings save and a Threat Check finish at once ended in a PostgreSQL deadlock. The save takes the
   trainer lock first now. `test_a_settings_save_during_a_finish_does_not_deadlock`.

5. The same deadlock with a Blunder Check finish and with the last solve of a puzzle session, in production
   since Phase 251, both reproduced. The save locks the open sessions of all modes before the settings row now
   (owner, 2026-12-16: fix it on this branch). `test_a_save_during_a_blunder_check_finish_does_not_deadlock`,
   `test_puzzles_off_during_the_last_solve_does_not_deadlock`.

### Rule round 6 (D-45, D-46, 2026-12-17)

- **Q-85 Should the engine also veto smaller threats? Decided: yes** (owner, 2026-12-17), built as D-47. Ten of the
  recorded smaller threats leave, among them Qxh3 in `anchor-419540-64`, which you had accepted on the round 5
  sheet. The rule changes no key; re-recording the engine scores
  moved four keys near the bar (engine noise, see SUMMARY).
- **Q-86 On the analysis board the veto checks at most four moves per position.** One recorded position, already
  decided, asked for nineteen searches. Threats past the fourth are drawn unchecked there. The drill checks all.

### Streak gaps outside Threat Check (SEED-261216-s5b, D-42 to D-44, 2026-12-17)

- **Q-82 A missed day that can still be made up, when you change the weekdays. Decided (owner, 2026-12-17):
  be generous.** With Mon/Wed/Fri, Monday's open session can still be finished on Tuesday. Changing the
  weekdays on that Tuesday counted Monday as missed at once, and with a single freeze the streak fell to 0.
  Now the day costs nothing: streak and freezes stay. Finishing its session after the change earns a freeze,
  but no longer adds a streak day. Misses whose window is over still count. Accepted: a weekday change can
  erase such a miss. `test_a_changed_schedule_costs_nothing_for_a_day_that_can_still_be_made_up`,
  `test_a_changed_schedule_still_counts_a_missed_day_that_is_over`,
  `test_a_session_finished_after_a_changed_schedule_keeps_the_streak`.
- **Q-84 Unticking today before midnight and ticking it again tomorrow skips the day for free.** The day
  settles as a day off. Repeated every day it holds a streak without training (found by the review, new with
  this fix; before it the re-tick counted the day as missed). Closing it needs "a change holds from
  tomorrow", so a stored date and a migration. **Accepted** under the owner's priorities of 2026-12-17 (no
  lost streaks first, cheating second).
- **Q-83 Two prod sessions were played to their end and never counted. Closed (owner, 2026-12-17): left as they are, no write.** User 975, 2026-11-28 (18 sequences):
  the streak is 74 with all 7 freezes, it would be 75. User 1776, 2026-12-11: they have not trained since, so
  the streak is 0 either way. Nothing written to prod. Planned under the same priorities: raise 975 by one
  day after the deploy (read the streak again first, the owner confirms the write), leave 1776. Days misjudged by a schedule change cannot be found, old schedules are not
  stored.

Found in shared code, fixed for all modes: a step or puzzle left and reopened on the same position kept
the move grades and the lit chip of the visit before (`useTreeMoveGrading`, `useTrainRevealTree`).

**What the UAT changed on dev, and how to put it back.** All of it is dev data, none of it is needed:

- User 14 (`Chess_player_lmao`, an existing test account) played two full Train days (2026-12-12
  and, with the dev clock, 2026-12-13): two Threat Check sessions, two puzzle sessions, two Blunder
  Check sessions, streak 2, Threat Check size set to 3, one report row (`threat_check_reports` id 1).
  At the close review it played a third day (dev clock +90 days): session 29, switched off and on
  mid-session (Q-59), finished with "Out of time: 1".
  For D-31 it played dev-clock days +91 to +94: sessions 33 (left open, expired), 40, 41 and 42.
  For D-33 and D-34 it played dev-clock days +110 and +111: session 43 (18 sequences, completed, 125 of
  169 points) and 44 (left open). Its Threat Check size went to 18 and back to 3.
  For D-35 its medal dialog was dismissed (2 Threat Check medals, week of Mar 29 on the dev clock).
  For finding 1 above it played the second sequence of session 44 up to its better move, and for D-37
  that move (a mistake, +0); the third sequence is still open.
  For D-39 it started sessions on dev-clock days +112 to +117 and answered a question or two in each.
  For D-40 it played the sessions of days +118 to +120 to their end (streak 3).
  Reset with `uv run python scripts/reset_train_state.py --user-id 14`.
- A guest account (user 171) was created by the guest flow and played Threat Check on three dev-clock
  days. The scheduled guest cleanup removes old guest accounts.
- Your dev account (user 28): one medal claimed in the dialog (Threat Check Points, week of
  2027-02-01 on the dev clock). Nothing else was played with it.
- The dev pool holds the 303 windows and 850 rejections of the fill run (Q-51).
- **Your own Chrome profile:** before I switched to headless Chrome I set `auth_token` (a 7-day dev
  token for user 28) and `dev_clock_offset_minutes` in `localStorage` of `localhost:5173` in your
  browser. I removed the clock offset again, but the previous `auth_token` value was overwritten
  (same user). If your dev login looks off, log in again.
