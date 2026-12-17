---
id: SEED-261215-p10
status: promoted
planted: 2026-12-15
planted_during: explore session during Phase 282 (Threat Check as a Train mode), while it waited for the owner spot-check
trigger_when: promoted 2026-12-15 into Phase 282 (D-33)
scope: the last step of Phase 282. Backend - one migration (best move on the window, the result on the served window), the better-move task, endpoint, resume and points, following Blunder Check. Frontend - the better-move step in the Threat Check drill, sharing BlunderCheckBetterMove's board, grading flow and browser engine, and its result on the solution. No new engine work when windows are prepared.
---

# SEED-261215-p10: Threat Check asks for a better move where the game's blunder happened

Promoted 2026-12-15 into Phase 282 (`.planning/phases/282-threat-check-train-mode/`, D-33 and AC-19), on
its branch. This reverses D4 below.

Blunder Check gives an extra point for finding a better move once the blunder was caught or missed.
Threat Check gets the same step: at the last question of a sequence, the position where the player in
the game ignored the threat and blundered, the trainer plays a move on the board, graded as in
Blunder Check.

## Why This Matters

The drill stops at "I see the threat". In a game that only helps when a good move follows. Every
sequence is already built around a position where a real player failed at exactly that step, and the
drill does not use it yet.

## What Was Established (2026-12-15)

- **No prior art**: no seed, phase or UAT item covers a move after the threat.
- **The grading data is stored** (dev DB, 325 windows, 1,202 questions, rules version 2): every final
  question is a clear threat, and has a `game_positions.best_move` and a `game_flaws` row with
  `missed_pv_lines`. These are the inputs of `better_move_graded_moves` and `resolve_better_move_tier`
  in `app/services/blunder_check_grading.py`.
- **A Threat Check window does not store the best move.** Blunder Check snapshots it (`key_uci`), so
  its task survives a deleted game.
- **Difficulty in Blunder Check** (prod, windows ended after 2026-12-01 12:00 UTC): the better-move
  point was earned in 76% of 796 caught windows and 59% of 711 missed ones. Median time to the move
  was about 9 to 15 s depending on the result, p90 27 to 42 s.
- **Points today**: a Threat Check sequence offers 8.4 points on average, with 2.3 threats at 3 points
  each. One more point is about 11% of the new total.
- **Reach**: 2.7 questions on average come before the final one. If every question is answered right
  with the same probability, about 4 in 10 sequences reach it at 70%, 5 in 10 at 80%, 3 in 4 at 90%
  (an estimate, not a measurement).

## Settled Decisions (2026-12-15)

- **D1 Only at the position that defined the sequence** (owner): the final question, where the game's
  blunder happened, whatever the answer there was (caught, smaller threat, wrong arrow, missed, timed
  out). A sequence that ends earlier on a wrong answer goes straight to the solution, as today.
  Reasons: a sequence can hold several threats, unlike Blunder Check's single blunder, and some are
  trivial; the defining position is the one where the reply was hard. It is asked at most once, so the
  drill stays a quick look.
  Set aside: asking after any missed threat that ends a sequence (Claude's first proposal), and asking
  after every caught threat.
- **D2 The threat is shown, the game's blunder is not** (Claude's recommendation, owner agreed): the
  threat stands on the board as a red arrow, also after a miss, so the task is always "you know the
  threat, now respond". The game's move is revealed on the solution.
- **D3 Points** (Claude's recommendation, owner agreed): 1 for a good or decent move, 0 otherwise, no
  timer, as in Blunder Check. The point counts as possible in every sequence, also in one that ends
  early, as unreached questions do (Phase 273 D-12).
- **D4 (reversed by the owner on 2026-12-15: built in Phase 282) Own phase, same release as 282** (Claude's recommendation, owner agreed): built after 282
  merges, so its finished review and gate are not reopened, and released together with it, so scoring
  does not change after launch with sessions and leaderboards live. Cost: the launch waits for this
  phase.
- **No check that the move stops the threat** (owner): the engine's grade is enough.

Defaults (Claude, overridable):

- **Copy says "Now find a good move", not "defend"**: the best reply can be a counterattack.
- **The best move is snapshotted on the window** when it is prepared (a new nullable column on
  `threat_check_windows`), so a deleted or re-analysed game cannot change or remove the task. The
  migration fills existing windows from `game_positions`. The graded alternatives are read live, as in
  Blunder Check; without them the browser engine grades every move except the best one.
- **The game's own blunder is graded wrong** by the server without a search, as in Blunder Check.
  This needs the review's point 1 below.
- **A reload during the step offers the task again**, so the point cannot become unreachable
  (review point 4).
- **No `THREAT_RULES_VERSION` bump**: the threat keys and verdicts do not change.
- **Shared, not copied**: the board, grading and retry flow of `BlunderCheckBetterMove` is made usable
  by both drills.
- **Spike's rules stepper and the points text** mention the extra point.

## Review Against the Code (2026-12-15)

The idea, D1 to D4 and the numbers above hold. These points were missing; the solutions are Claude's
recommendations, overridable.

1. **Skip a blunder that is also the stored best move.** In 1 of the 325 dev windows (id 258, `c4c5`)
   `game_positions.best_move` is the game's blunder itself. `resolve_better_move_tier` checks the best
   move first, so the trainer would read "Well played" for the move the solution calls a blunder.
   Blunder Check has no such window (0 of 3,094 on prod). The preparation skips an anchor whose best
   move is the blunder or is not stored; the migration deletes unserved windows of that kind.
2. **Draw every threat, not one.** 81 of the 325 final positions have more than one key move, and 32
   also have smaller threats. The step draws them as the solution does: key threats red, smaller ones
   thin. The answer to the final question therefore has to send the key to the browser, a deliberate
   exception to 273's AC-9 (a grade reveals only its own result).
3. **The step is due when the last question has a result**, not by the window's outcome. Blunder Check
   decides by outcome (`BETTER_MOVE_OUTCOMES`); here "missed" can also come from an earlier question,
   where there is no step.
4. **A window stays current until its better move is played.** The last answer sets the outcome, so
   after a reload `_progress` would name the next window and `unseenSolutionPosition` would open the
   solution, which shows the game's move. A window with a pending better move counts as open in
   `_progress` (Blunder Check's repository does this), and `start_window` returns the task again.
5. **The result needs its own columns**: the trainer's move, its tier and the time on
   `threat_check_session_windows`, as on `blunder_check_windows`. The best move on
   `threat_check_windows` alone is not enough.
6. **The Threat Check tab gets the browser grading engine** (`useTrainGradingEngine`, one per session,
   as in `BlunderCheckTab`). It has none today.

## The Solution Screen (second explore session, 2026-12-15)

Recorded as D-34 in Phase 282's `CONTEXT.md`. The owner missed a chip for the best move on the solution,
and the trainer's own better move needs one too. In one row the last question would show up to five chips:
Arrow, Threat, Move, Best, Game.

**The better move is its own step in the top row**, after the questions: `✓ M1  ✓ M2  ✗ M3  ~ Reply`.
Each step shows only its own lines, at most three:

| Selected step | Whose move | Line chips |
|---|---|---|
| an earlier M that held a threat | the opponent's after a pass; Best is the player's | Arrow, Threat, Best |
| an earlier M without a threat or borderline | the opponent's after a pass | Arrow, if one was drawn |
| the last M | the opponent's after a pass | Arrow, Threat |
| Reply | the player's | Move, Best, Game |

Reasons: the threat lines start after a pass and the others in the position itself, so one row mixed two
questions; Reply is the same screen as Blunder Check's solution; the drill has the same order. A sequence
has 3 to 5 questions (325 dev windows), so the top row holds at most 6 chips.
Set aside: naming the game's move only in the text (its line shows why the blunder fails), and two chip
rows under one question (height on phones).

Settled (Claude's recommendations, owner agreed):

- **S1 A Best chip on the earlier questions that held a threat.** A sequence that ends early has no Reply
  step and would never show what to play. The last question has none, its Best is under Reply. All 437
  earlier threat questions on dev have a stored `game_positions.best_move`: a read and a response field,
  no engine work and no migration.
- **S2 The solution opens on Reply** when the sequence has that step, else on the last question reached.
  The trainer saw the threat during the step, so the new information is their move's grade and the game's
  blunder.
- **S3 The label is "Reply".** "Move" would clash with the Move chip and with M1, M2; "Best" would be
  wrong when the trainer played something else.

Defaults (Claude, overridable):

- The better move's result and the "Game move:" line stand on Reply, no longer on the last question.
- The report button is hidden on Reply: it reports a question's threat key.
- Reply draws no red threat arrows. The threat is one tap away on the last M.
- Reply opens with the trainer's own move lit.
- A session that closed before a move was played still shows Reply, without a mark, with Best and Game.
- Back from Analyze also restores the Reply step.
- A window without a better-move step (served before the column existed) keeps today's last question, with
  its Game chip and game-move line.
- Without the game's row (a deleted game) an earlier question has no Best chip.

## Constraints

- No `points_possible` rescale for prod: the beta went there with release #555 on 2026-12-15, and 282's
  migration B deletes its sessions (282 D-32), so every public session starts on the new points.
- The score-gaming table (`reports/threat-check/score-gaming-2026-12-12.md`) has to be recomputed with
  the extra point, since 282's L-4 re-check compares real trainers against it. The thoughtless
  strategies have no rule for this step, so give both bounds: the point never earned and always earned.

## Related

- SEED-261204-z0n and Phases 273 and 282: Threat Check. Its D11 (no merge with Blunder Check) stands:
  this step asks for a reply to a known threat, not whether a given move is safe.
- Phase 249 D-17 and quick 261123-lb8: Blunder Check's better move, its grading and its points.
- `app/services/blunder_check_service.py` (`_better_move_task`, `submit_better_move`,
  `_resume_better_move`), `frontend/src/components/train/blunder-check/BlunderCheckBetterMove.tsx`,
  `app/services/threat_check_service.py`, `frontend/src/lib/threatCheckDrill.ts`.
