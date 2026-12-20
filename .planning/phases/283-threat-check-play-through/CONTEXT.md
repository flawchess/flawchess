# Phase 283: Threat Check sequences are played through

Promoted 2026-12-20 on the owner's "Yes" to "promote play-through to a phase and write its
CONTEXT.md". No seed: the idea is the owner's, from the first look at Threat Check user data three
days after launch. Branch `phase/283-threat-check-play-through`, main checkout. Backend (no
migration), frontend, copy, one dashboard note, one script.

## Problem

A wrong answer ends a Threat Check sequence (Phase 273 D-09). With 73% of answers right and 3.6
questions per sequence, 31.5% of sequences are cleared and the average score is 44.5%. Blunder Check
runs at 62 to 70%, and 22 of the 24 trainers who play both score lower in Threat Check. Only 47% of
sequences reach the last question, which is the real blunder of the game and carries the better-move
step. The owner wants an average score between 60 and 75%.

## Facts the decisions rest on (prod, 2026-12-17 to 2026-12-20)

- **Sample:** 390 judged sequences, 995 answers, 30 users. Score 1,614 of 3,629 points (44.5%).
- **Estimate under play-through:** the observed pass rates per question type applied to all 1,413
  questions of the served sequences, plus the better-move point at its current 72%, give 68.7%
  (overall rates), 68.3% (each user's own rates) and 66.5% (first-question rates only, the cautious
  figure, since later questions were answered only by trainers who passed the earlier ones).
- **Per user:** the points rate on answered questions has a median of 65% (quartiles 61 and 77). 3
  of 26 users are below 50%, against 17 of 26 on today's score.
- **Length:** 2.55 of 3.62 questions per sequence are answered today. Play-through adds 42% more
  questions and gives every sequence the better-move step. A 6-sequence session has a median of 4.4
  minutes now.
- **Points per sequence:** 4.1 scored today, about 6.3 estimated. Possible points (9.3) already count
  every question, reached or not, so Score % keeps its definition.
- **A threat often stays on the board:** after a threat question, the next question's key holds the
  same move in 20.5% of cases (391 of 1,909 pairs in the rules-version-5 pool). Trainers who caught
  the first one pass such a repeat at 86% (n = 43), against 64% for a new threat (n = 142).
- **Subtle threats** (SEED-261220-s7t) pass at 14% and are not touched here. Their regrade on top of
  play-through would give about 77%, above the target.
- **Code:** the sequence replays the real game, so an answer never changes what comes next. The one
  place that ends a window on a wrong answer is `threat_check_service._write_grade`. The better-move
  step is already due "once the last question has a result, whatever it is"
  (`repo.pending_better_moves`). The answer response has `window_ended` and `next_prompt`, and the
  client's reducer (`threatCheckDrill.graded`) continues whenever a next prompt arrives.
- **Timer and points constants are not key-relevant** (`_NOT_KEY_RELEVANT` in
  `tests/services/test_threat_rules_version.py`), and this phase changes no key or verdict.
- **Score % board:** its publication (Phase 282 L-4) rests on `scripts/threat_check/score_gaming.py`,
  which plays windows as "the first wrong answer ends it". Under that rule "always No threat" scores
  10 to 12% and "always the most valuable capture" 21 to 23%.
- **Leaderboard weeks** are UTC ISO weeks, Monday to Monday (`train_leaderboard.py`).

## Decisions

D-01 to D-03 are the owner's (2026-12-20). D-04 onward are implementation decisions (Claude,
overridable).

- **D-01 Play through.** Every question of a sequence is asked, whatever the answers before it. The
  sequence ends with the answer to its last question.
- **D-02 Target:** an average Score % between 60 and 75%, read on real trainers after the release.
- **D-03 Subtle threats later.** The regrade stays in SEED-261220-s7t and is judged against the
  score level this phase produces.
- **D-04 Points unchanged:** 3 for the biggest threat, 1 for a smaller one, 1 for a correct No
  threat or an accepted unclear answer, 1 for the better move, 0 for a wrong answer or a timeout.
  `points_possible` stays frozen at composition.
- **D-05 Outcome without a migration.** `outcome` and `ended_at` are written with the last
  question's grade. CLEARED means every question passed. Otherwise the outcome is the kind of the
  first wrong answer (missed, wrong arrow, false alarm, timeout). `outcome IS NOT NULL` keeps
  meaning "judged", so the boards and the dashboard queries stay as they are.
- **D-06 No answer is shown mid-sequence.** A wrong answer gets its grade flash as today (a drawn
  arrow is held in the wrong colour for `ARROW_HOLD_MS`), then the moves toward the next question
  play. The key of every question stays on the server until the sequence is over (Phase 273 AC-9
  holds unchanged). Reason: in one case in five the next question asks for the same move, so a
  reveal would hand over 3 points. The owner raised this and was not sure it is a problem. Without a
  reveal there is nothing to weigh, the build is smaller (no new response field, no new hold
  constant), and the solution opens some seconds later with every question's lines. A reveal is
  deferred, not rejected.
- **D-07 A timeout scores 0 and the sequence goes on.** In the running drill the next question
  follows at once, with no gate. A question that ran out while the trainer was away is settled as a
  timeout by the reload, and the next question then waits at a Ready gate between the two
  questions. *Changed during the build (2026-12-20):* the first text had the reload issue the next
  question at the time of the read. That starts a 12-second clock at the moment the trainer opens
  the page again, before they have found the board, and a second timeout would follow the first
  for no fault of theirs. The gate costs one tap and the server already had the idempotent `begin`
  for it. A sequence parked at such a gate with a wrong answer behind it is ended when its session
  closes (first wrong answer as outcome, `ended_at` = the last answer), so that parking cannot keep
  a bad sequence off the boards. A sequence at its first gate stays unjudged, as before.
- **D-08 A closing session** (its day is over, or the size was set to 0) settles a question on the
  clock as a timeout, as today, and the sequence ends there. Questions after it stay unanswered,
  their points count as possible, and the outcome follows D-05.
- **D-09 The better move** keeps its rule and its point. Every sequence played to the end now
  reaches it.
- **D-10 The solution** lists every question with the trainer's answer. "Not reached" remains for
  sequences that ended before this phase and for D-08.
- **D-11 No rules version bump and no pool refill.** Keys and verdicts do not change.
- **D-12 History is not rewritten.** Sequences judged before the release keep their outcome and
  points. The dashboard's score chart will show a step on the release day.
- **D-13 The answer response keeps its shape.** A cached client build continues on `next_prompt`
  and plays through.
- **D-14 Copy:** the rules text and rules page, Spike's intro where it says a wrong answer ends the
  sequence, the two dashboard notes ("Questions after a wrong answer count as possible points",
  "the wrong answer that ended it"), the module docstrings, README if it states the rule, and a
  changelog bullet.
- **D-15 The Score % board is measured again.** `score_gaming.py` plays windows through, and its
  report is written again. The owner re-reads the publish verdict of Phase 282 L-4 with the new
  numbers: a no-skill strategy now keeps scoring after its first wrong answer.
- **D-17 Every answer keeps its feedback (owner, 2026-12-20).** A right answer looks and sounds as
  before. A wrong one says what went wrong without showing the solution: the grade line in the
  wrong colour with "(+0)" ("Missed threat", "Not the threat", "False alarm", "Time is up"), the
  wrong-answer sound, and a drawn arrow held in that colour. This is the feedback Threat Check
  already had (it has no flying points badge as Blunder Check has); the phase only makes it appear
  before the next question instead of before the solution.
- **D-19 A points badge on every answer, and every answer's feedback is held (owner, 2026-12-20,
  after playing the build).** Played through, the feedback between two questions was too fast to
  follow: a drawn arrow was held 900 ms and "No threat" or a timeout played on at once. Now every
  answer gets Blunder Check's badge over the board (`TrainPointsFlash`): a gain is a green "+N"
  that flies into the session score, where one coin drops per point; a mistake is a gray "+0" that
  pops in place (this replaces the red badge of D-17's first wording; the red grade line and the
  wrong-answer sound stay). The feedback stays on the question's own board for `FEEDBACK_HOLD_MS`
  = 1,200 ms after every answer, the time the last answer of a sequence already had
  (`THREAT_CLOSING_MS`). The constant replaces `ARROW_HOLD_MS` and is added to the server's prompt
  time after every answer, so the hold never comes out of the next question's 12 seconds. Sounds
  follow Blunder Check: a spotted threat keeps its full-score sound and a smaller one the partial
  sound, a correct "No threat" is silent at the grade because its sound is the coin. A sequence of
  four questions takes about 2.5 s longer than before the phase. No rules version bump (a timer
  constant, `_NOT_KEY_RELEVANT`).
- **D-18 The solution opens on Reply, as before (owner, 2026-12-20).** The first build opened it on
  the first wrong answer before the last question. The owner wants the last position: the chips
  mark every wrong answer and the trainer goes back to them on their own. So nothing changes in
  where it opens (Reply, or the last question of a sequence without it). What stays from the
  first build is the headline: a sequence with several wrong answers counts the right ones
  ("2 of 4 moves answered correctly"); with one it keeps that answer's headline.
- **D-16 Release at a week boundary** (recommended, the owner's deploy call): points per sequence
  rise by about half, so a mid-week release mixes two regimes on the Points board of that week.

## Deferred

- The subtle-threat regrade (SEED-261220-s7t).
- Showing the missed threat on the board right after a wrong answer (D-06).
- A longer clock on the first question (4.6% timeouts and 20% false alarms there, against about 1%
  and 9 to 13% later).
- A Continue gate after a timeout, so a trainer who looked away does not time out on every question
  that follows.
- A middle rule (one mistake allowed). Not estimated.
- A marker of the rule change on the dashboard charts.

## Acceptance criteria

| # | Outcome | Check |
|---|---------|-------|
| AC-1 | A wrong answer before the last question (missed, wrong arrow, false alarm, timeout) leaves the sequence open: `window_ended` is false and the next prompt is issued | service tests, one per kind |
| AC-2 | The sequence ends with the last question's answer, right or wrong. The outcome is cleared only when every question passed, otherwise the kind of the first wrong answer | service tests (no mistake, one mistake, two mistakes of different kinds) |
| AC-3 | Points after a mistake count: a sequence with a wrong first answer and right answers after it scores the later questions; `points_possible` is unchanged | service test |
| AC-4 | The better-move step is offered after the last question of a sequence with earlier mistakes, and its point is added | router test |
| AC-5 | No response before the sequence's end carries a key: the answer response to a wrong answer holds the result and the next prompt only, and the solution endpoint refuses while questions are open | router tests |
| AC-6 | The next question's clock after a wrong answer starts after the feedback hold and the move animation, as after a right one (D-19; first text: the hold after an arrow only) | router test on the next prompt's time |
| AC-7 | A reload after a wrong answer resumes at the next question; a reload on an expired question settles it as a timeout and waits at a Ready gate for the next one (D-07 as changed) | router tests |
| AC-8 | A closing session ends a sequence at the question on its clock (D-08); the sequence is judged and its unanswered questions score 0 | service test |
| AC-9 | The solution of a sequence with two mistakes lists every question with the trainer's answer and result | router test, frontend test |
| AC-10 | The drill continues after a wrong answer: grade flash, then the next question; the solution opens after the better move | reducer unit tests, component test |
| AC-11 | A session's points and its Score % on the end screen and the boards count the points after a mistake | service test of the session result, leaderboard repository test |
| AC-12 | No user-facing text says a wrong answer ends a Threat Check sequence; the rules state the new rule | unit test of `trainRules`, grep in SUMMARY |
| AC-13 | The dashboard notes describe the outcome as the first wrong answer; its queries are unchanged | frontend test of the notes, existing query tests stay green |
| AC-17 | After a wrong answer before the last question the drill shows the grade in the wrong colour with "+0", plays the wrong-answer sound, holds a drawn arrow in that colour and draws nothing of the answer; a right answer's feedback is unchanged (D-17) | component tests, browser UAT |
| AC-18 | A question that ran out away from the drill leaves a Ready gate between two questions; Ready plays only the moves after it; a sequence parked there with a wrong answer ends when its session closes (D-07) | router tests, reducer and component tests |
| AC-19 | The solution of a sequence played through opens on Reply, also with a wrong answer before its last question, whose chip is marked wrong; several wrong answers change the headline (D-18) | component tests, reducer test |
| AC-20 | Every answer shows the points badge (green "+N" for a gain with one coin per point as it lands in the score, gray "+0" for a mistake) and its feedback stays `FEEDBACK_HOLD_MS` on the question's board; the server adds that hold to the next prompt after every kind of answer (D-19) | router test over five answer kinds, reducer and component tests, browser UAT |
| AC-14 | Score gaming under play-through: the two no-skill strategies measured, report in `reports/threat-check/`, numbers in SUMMARY | script run and script test; owner verdict (D-15) |
| AC-15 | In the running app a sequence with a deliberate mistake on its first question plays to its end, offers the better move and shows every question in the solution | browser UAT, by Claude |
| AC-16 | The average Score % of real trainers in the first full week after the release is between 60 and 75% | prod query in UAT.md with the decision rule (below 60: open SEED-261220-s7t; above 75: owner decides); a time leg |
