---
id: SEED-261221-h3p
status: closed
closed: 2026-12-24
promoted_to: Phase 284
promoted: 2026-12-21
planted: 2026-12-21
planted_during: owner guest walkthrough at the beginner level, the day guests started landing on /train (#569)
trigger_when: The owner picks it up. It bears directly on the guest Train landing read planned for late Feb 2027 (17% 14d return, 18% Train start baselines), so shipping it early keeps that read clean
scope: Medium, one phase. Session composition for own, red-herring and foreign puzzles while the reveal tour is unfinished (`train_repository.py`, `train_pool.py`, `train_foreign.py`), one Hilda line (`trainBotCopy.ts`), tests. No migration expected
---

Promoted: 2026-12-21 to Phase 284 (`phases/284-puzzle-difficulty/`, branch `phase/284-puzzle-difficulty`).

# SEED-261221-h3p: easy puzzles while Hilda teaches the controls

**Status 2026-12-21:** promoted to Phase 284 on the owner's word. The decisions below and the ones
taken at promotion are locked in `phases/284-puzzle-difficulty/CONTEXT.md`; read that file first.

**Closed 2026-12-24:** shipped with Phase 284, released 2026-12-21 in #571. The open reads (first-session
request time, completion and puzzle-1 solve rate) are Phase 284 UAT L-2 and L-3; what was deferred is in that
phase's `SUMMARY.md`.

## Decided (owner, 2026-12-21)

- **The rule:** in Personalized Puzzles, every puzzle served while the reveal tour is not finished
  (`reveal_tour_stage` below 3) has a Maia best-move probability of 50% or more
  (`game_flaws.maia_best_prob`). No facepalm cut. A hard cut, at every player level. Normally that
  is the first session, whose three puzzles carry the three tour parts; a user who leaves early
  keeps the rule until the tour is done. Final after two other versions the same day: facepalm
  70% alone (says little about puzzles from material given away) and Maia 30% with facepalm 70%
  (tried on the sample sheet and dropped; it solves as often but leaves a third of the first-puzzle
  supply, see the comparison below).
- **No curated set.** The draw does it (option 1 below).
- **First puzzle:** an only-one-move puzzle that wins material (the missed-material kind).
- **Users with imported games too, own first:** their own blunders that pass the cut, topped up
  with easy blunders of similarly rated players.
- **After the tour, at every level:** no only-one-move puzzle with a best-move probability below
  15% (about one puzzle in ten, own blunders included). Locked at 15% by the owner at promotion.
- **At promotion (owner):** the onboarding cut covers the whole session started while the tour is
  unfinished, whatever its size; red herrings stay out of onboarding sessions; a draw that finds
  too few puzzles above 50% is filled with the best available instead of a shorter session.
- **No extra floor for lost positions:** the existing servability rules stay as they are (at least
  20% expected score before the blunder, about -3.8 in eval; second-best move not winning by +2.0
  or more).

## Why This Matters

The first puzzle a new user sees should be solvable and should show what Train is good for. Today
it is a coin flip. The owner, as a guest at the beginner level, got a first puzzle whose game move
had a facepalm score of 1% ("hard to spot"): best c5 at -2.6 against b5 at +1.4, no tactic a
beginner can see. Wrong call, wrong move, 0 points, while Hilda's tour was still explaining what a
result is.

Since #569 a guest lands on /train, so this is the first thing most new visitors do.

## Cause

A user without own puzzles gets foreign blunders (`train_foreign.py`). Phase 263 D-14 made that a
plain random draw among servable blunders in the rating band, with no facepalm input, because the
facepalm work was not finished then. The 263 CONTEXT lists "facepalm-weighted filler draw" as a
deferred idea. D-16 only guarantees that the first puzzle of a first-ever session is sharp (only
one move works), which tends to pick the harder half.

## Measured, prod, 2026-12-21

Servable foreign blunders from a 2% game sample, by the owner's raw rating at game time (level
+/- 150), scored with `facepalm_expr(FACEPALM_DRILL_LAMBDA)`. The statement is
`foreign_band_candidates_stmt` with the score added as a column.

| Level | Servable | Below 10% | 10 to 50% | 50 to 70% | 70% and up | Median |
|---|---|---|---|---|---|---|
| Beginner (1000) | 4342 | 19% | 35% | 14% | 33% | 45% |
| Intermediate (1500) | 5225 | 20% | 37% | 13% | 30% | 41% |
| Advanced (2000) | 3583 | 21% | 36% | 14% | 29% | 41% |

- More than half of the filler puzzles are "hard to spot" (below 50%) at every level.
- A three-puzzle first session holds at least one puzzle below 10% in about 47% of cases
  (1 - 0.81^3) and is all "easy to spot" in about 4% (0.33^3).
- Nearly every row is scored (4338 of 4342), so a facepalm cut costs no supply through NULLs.
- The facepalm score is built on Maia probabilities at the mover's rating, so "easy" already means
  easy for that level. The three levels need no separate handling.

## Spot-check sheet, prod, 2026-12-21

`temp/train-easy-draw/sample_easy_draw.py --db prod` (read-only, gitignored) draws with the app's
statement, applies the exact pinned-Elo band and the 0.70 cut, and writes five example sessions
per level as board diagrams to `temp/train-easy-draw/easy-draw-samples.html`.

| Level | Servable in band | Easy (70% and up) | Easy, only one move | Easy, several moves |
|---|---|---|---|---|
| Beginner | 340 | 106 (31%) | 46 | 60 |
| Intermediate | 468 | 136 (29%) | 49 | 87 |
| Advanced | 601 | 204 (34%) | 85 | 119 |

So about 13% of servable blunders are easy and sharp, the supply for slot 0.

**The 70% cut does not make every puzzle easy to solve.** The facepalm score says the game move
was an obvious blunder. That equals "the best move is easy to find" only for one of the two kinds
(orchestrator reading of the 45 sampled puzzles, owner spot-check pending):

- **Missed material** (`material_missed` above `material_loss`), only one move: Rd8# in one, Qxb8
  wins a rook, Qxh5 wins the queen, Bxd1 wins the queen. Obvious once seen, a real payoff. These
  are tutorial grade.
- **Gave material away** (`material_loss` only), only one move: the single move that saves a piece
  or holds the position (c6 at -1.7 against -4.0, Kf6 at +3.8 against -1.2). The game move was
  silly, the saving move is not always easy.
- **Gave material away, several moves**: most moves are fine and the game move hung a piece. Easy
  to pass and it teaches "several", but some start from a lost position (best move at -3.8).

## Puzzle difficulty: Maia's best-move probability (prod, 2026-12-21)

Owner, after reading the sheet: the facepalm score tracks puzzle difficulty for missed material
but not for material given away, and Personalized Puzzles has no difficulty measure. Hard puzzles
whose answer is an engine line teach nothing, least of all to beginners.

**The measure is already stored:** `game_flaws.maia_best_prob`, Maia's probability for the best
move at the blunderer's rating. 98% of solved own puzzles carry it (18,971 of 19,335).

Checked against real solves: first attempt per user and position, own and foreign puzzles, owner
excluded, about 7,400 attempts by about 300 users. "Solved" is a good move (`move_quality = 2`).

| Best-move probability | Only one move: n | solved | Several moves: n | solved |
|---|---|---|---|---|
| Below 5% | 304 | 30% | 1178 | 47% |
| 5 to 15% | 448 | 37% | 1118 | 50% |
| 15 to 30% | 598 | 45% | 989 | 56% |
| 30 to 50% | 608 | 57% | 654 | 65% |
| 50 to 70% | 484 | 68% | 326 | 73% |
| 70% and up | 537 | 81% | 162 | 79% |

Against the facepalm score on the same attempts (correlation with "solved"):

| Puzzle kind | n | Facepalm | Best-move probability | Solved at facepalm 70%+ |
|---|---|---|---|---|
| Only one move, missed material | 1649 | 0.31 | 0.35 | 79% |
| Only one move, gave material away | 1328 | 0.14 | 0.33 | 59% |
| Several moves, gave material away | 3752 | 0.11 | 0.19 | 61% |
| Several moves, missed material | 674 | 0.20 | 0.19 | 74% (n 38) |

This confirms the owner's reading: for material given away the facepalm score says little about
the puzzle, the best-move probability says about as much as it does elsewhere.

**It is relative to the level.** Only-one-move puzzles, own games, by the player's rating:

| Rating | Below 15% | 15 to 50% | 50% and up | Share of all puzzles below 15% |
|---|---|---|---|---|
| Below 1200 | 34% | 50% | 71% | 11% |
| 1200 to 1799 | 34% | 49% | 74% | 11% |
| 1800 and up | 35% | 59% | 82% | 9% |

So one cut on this value takes the same share and the same relative difficulty from every level.

Limits: solvers beat Maia's number at the low end (30% solved below 5%), because they know a
puzzle is there. There is no cliff, the curve is smooth, so a cut is a judgement. For
several-moves puzzles the value understates how easy the puzzle is (other good moves also pass);
the Maia probability of all good moves together is not stored.

**Leaderboard:** the Accuracy board counts own puzzles and red herrings only, foreign puzzles
never. A cut applied to every level changes nobody's relative standing. Today's average is 1.75
points per puzzle below 1200, 1.81 from 1200 to 1799 and 1.97 from 1800 up, so the board leans
towards stronger players, not beginners. Easier puzzles for beginners only would be the unfair
variant.

Both proposals from this data were taken by the owner the same day, see "Decided".

**Sample sheet under the 50% rule** (`temp/train-easy-draw/easy-draw-samples.html`, regenerated):

| Level | Servable in band | Pass the cut | Only one move | of those, win material | Several moves |
|---|---|---|---|---|---|
| Beginner | 289 | 59 (20%) | 37 | 24 | 22 |
| Intermediate | 557 | 153 (27%) | 104 | 68 | 49 |
| Advanced | 561 | 173 (31%) | 109 | 60 | 64 |

The first-puzzle supply (only one move, wins material, passes the cut) is 8 to 12% of servable
blunders, the several-moves supply 8 to 11%.

**The combined rule (Maia 30% and facepalm 70%), tried and dropped by the owner.** Same first attempts as above:

| Rule | First-puzzle kind: n, solved | Other only-one-move: n, solved | Several moves: n, solved | All: share of puzzles, solved |
|---|---|---|---|---|
| No cut | 1649, 57% | 1328, 52% | 4426, 56% | 100%, 55% |
| Facepalm 70% | 266, 79% | 485, 59% | 1323, 61% | 28%, 63% |
| Maia 50% | 643, 76% | 377, 72% | 488, 75% | 20%, 75% |
| Maia 30% and facepalm 70% | 264, 79% | 300, 71% | 390, 75% | 13%, 75% |

The combined rule solves as often as Maia 50% (75%) with a slightly easier first puzzle, and it
keeps the game move an obvious mistake, so the reveal has something to show. It costs supply: 13%
of puzzles pass instead of 20%, and the first-puzzle kind is the bottleneck (a missed win at
facepalm 70% already implies a high best-move probability: 264 of 266 pass the 30%).

Foreign draw under the combined rule (the sheet has since been regenerated for Maia 50%):

| Level | Servable in band | Pass | Qualify as first puzzle | Several moves |
|---|---|---|---|---|
| Beginner | 294 | 45 (15%) | 10 (3.4%) | 15 |
| Intermediate | 512 | 70 (14%) | 22 (4.3%) | 26 |
| Advanced | 578 | 113 (20%) | 38 (6.6%) | 47 |

At 3.4% a draw needs about 90 servable in-band blunders for a 95% chance of one first-puzzle
candidate and about 135 for 99%. Today's draw looks at 40 games and gets about 26. The sample
script needed 1,500 sampled games for 294 servable in band at the beginner level, so the
onboarding draw would have to read roughly 500 to 700 games under this rule. Under the final rule
(Maia 50%, first-puzzle share 8 to 12%) about 35 to 55 servable in-band blunders give a 99% chance
of a first puzzle, so roughly 200 to 300 sampled games, or a tighter band prefilter. Measure the
statement on prod against the 0.5 s budget before promotion.

**Blunder check needs nothing new.** Its facepalm score is built from Maia probabilities and
predicts the catch rate on first serves (prod, 2,571 blunder windows, owner excluded,
correlation 0.30): below 30% the blunder is caught 18% of the time, from 90% up 68% (allowed
losses). The main arm already cuts at 0.70; only the exploration arm serves below it, on purpose.

**Threat check has no Maia value stored.** The natural one is Maia's probability of the threat
move in the position with the opponent to move. Noted in SEED-261220-s7t.

## Options

1. **Easy-first draw.** While the reveal tour is pending (`reveal_tour_stage` below 3), the foreign
   draw prefers blunders at or above `FACEPALM_SCORE_MIN` (0.70, the "easy to spot" cut blunder
   check already uses) and falls back to the best available when the sample holds too few. Slot 0
   stays sharp. Hilda says the first three are easy ones. Per level for free, no curation, no new
   puzzle source. Supply at today's sample size is thin: about 26 candidates per statement, about
   a third easy, about 38% of those sharp, so the first-session draw needs a wider sample (check
   the 0.5 s latency budget of `train_foreign.py`).
2. **Curated set, 3 puzzles.** Hand-picked positions, the same for everyone. Each can be matched to
   its tour part (result, chips and stepping, sidelines and Analyze) and Hilda's copy can name what
   is on the board. Needs a static puzzle source with its own composition, grading and reveal
   branches: Phase 263 D-03 deleted exactly that path (the lichess warm-up fillers) on 2026-11-23.
   The stored answer keys must follow every change of the key format and the servability rules.
3. **Curated set, 9 puzzles** (3 per level). Option 2 with three times the curation. Worth it only
   if a hanging-piece puzzle would make an advanced player doubt the product.

Chosen: option 1. The draw after the tour stays as it is (owner, 2026-12-21), so a guest without
games meets the hard tail again from puzzle 4 on; revisit only with data from the sessions after
onboarding.

## Open at promotion (history)

Settled in the Phase 284 CONTEXT. The list as it stood before promotion:

- **Red herrings.** A herring has no blunder and so no facepalm score. Read literally, the rule
  keeps herrings out of the onboarding puzzles, and the "several moves" example the tour order
  wants in slot 2 or 3 (`_first_session_order`) is then a soft easy blunder. Proposal: do that.
- **Too few easy puzzles in the draw.** A hard cut can leave a session short or empty. Proposal:
  widen the sample for onboarding draws first (today 40 games; 8 to 12% of servable blunders
  qualify for the first puzzle), and if it is still short, fill with the blunders of the highest
  best-move probability available instead of serving fewer than three puzzles.
- **First-puzzle fallback order:** easy only-one-move that wins material, then any easy
  only-one-move, then any easy.
- **Due repeats while the tour is unfinished.** A user who abandons the tour and returns days later
  can have own puzzles due. Proposal: the cut applies to newly drawn puzzles only; a due repeat is
  served as scheduled.
- **Hilda's wording** for "these three are easy ones".
- **Latency:** the wider onboarding sample must stay inside the budget in `train_foreign.py`
  (0.5 s for the band step on prod); run the prod EXPLAIN before the merge.

## Related

- Phase 263 CONTEXT (`.planning/milestones/v2.32-phases/263-foreign-blunder-fillers/`): D-14, D-16
  and the deferred facepalm-weighted draw.
- SEED-200 (closed, Phase 240): the tour split into three parts and the sharp-first order.
- `_first_session_order` in `train_repository.py`: the slot rules a new draw must keep.
