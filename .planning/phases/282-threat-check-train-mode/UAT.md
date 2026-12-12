# Phase 282 UAT: owner legs, decisions and questions

The phase was implemented autonomously (CONTEXT.md, "Working mode"). This file collects everything the
owner answers in one human UAT before the merge. Claude's recommendation stands unless the owner says
otherwise.

## Owner legs

More legs are added as the phase proceeds (Spike's steps, Score % verdict, phone check, prod pool fill).

### L-1 Rule round 5: label the sheet (D-10, AC-4)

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
  are still being tuned. Your report goes straight to the people who tune them.", reasons as decided
  ("Not a real threat", "A threat was missed", "My answer should count"), comment placeholder "What did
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
  then one doubtful key in 1,742.
- **Q-14 Seen on the sheet, older than round 5: a move that wins more can read as a delay of a move that
  takes the same piece sooner** (G1 entry 5: g5 wins the pinned knight, 3, and is the delay of Bxf6+, 2,
  missing the stand-out exemption by 0.008). A trainer who draws g5 gets a wrong arrow. Same
  recommendation: round 6.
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
  its score. The MVP's "Play another session" button therefore goes (step 6). A trainer who wants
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
- **Q-26 A window that was on screen but not ended when its session closed is not served again and
  is not scored.** This happens on a resize that completes the session and on expiry. The window
  stays stored (AC-7: a shown window is never served twice) with no outcome; the session's result
  and, in step 5, the boards count only windows played to an end. It opens a small dodge: show a
  window, leave it, lower the size, and the window does not count. I judged that acceptable (it
  costs a settings change per window and the same dodge exists by letting the day run out);
  counting it as zero points would instead punish a trainer whose day simply ended mid-window.
  Recommendation: keep, look at it again with the Score % verdict (AC-12).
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
