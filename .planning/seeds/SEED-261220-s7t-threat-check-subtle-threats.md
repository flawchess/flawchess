---
id: SEED-261220-s7t
status: dormant
planted: 2026-12-20
planted_during: first look at Threat Check user data, three days after launch (390 judged sequences, 995 answers, 30 users, 2026-12-17 to 2026-12-20)
trigger_when: The owner promotes it. The design is decided (2026-12-21); nothing else is waited for
scope: Medium, one phase and one rule round. A stored Maia probability per graded line (migration), two exclusion rules in the Threat Check preparation (`threat_check_rules.py`, `threat_check_windows.py`, `threat_check_prep.py`, the regrade), a rules version bump, a one-off Maia pass over the unserved sequences and a pool refill. No UI change expected beyond a copy check
---

# SEED-261220-s7t: threat questions nobody can answer are not asked

**Status 2026-12-21:** dormant, design decided in an explore session (see "Decided"). No phase, no
branch, no code. The seed started on 2026-12-20 as "subtle threats that nobody draws" with a regrade
as the leading idea; the owner chose exclusion instead and added a Maia cut.

See also SEED-261220-d5g: the first twelve Disagree reports read position by position. It shows
that the class below is a mix of wrong keys and keys that are right and only hard.

## Decided (owner, 2026-12-21)

Two rules, shipped as one rule round. A threat question that either rule hits is **not asked**:
a lead position is played through (like a position outside the eval band today), and a sequence
whose last question is hit is not built.

- **D1, the Maia cut.** A threat question is not asked when Maia gives its key less than 15%:
  the probability summed over the accepted key moves, on the board after the pass (the null-move
  board the grader already builds), at the game player's pinned Elo (`responder_elo`). Owner:
  "the maia cut is settled".
- **D2, the class.** A threat question is not asked when its key holds no capture that pays on its
  own square, no mate, and a forced win of one pawn at most (engine-only keys included). This is
  the definition under "Why This Matters". It narrows the owner's earlier call "clean pawn wins
  are threats" (the comment on `THREAT_MIN_MATERIAL`) to: a pawn won by a capture that pays is a
  threat, a pawn won three plies later is not asked.
- **D3, excluded, not regraded.** The owner asked why these questions should not simply be left
  out instead of accepting both answers, and chose exclusion. Reasons under "The Idea".
- **D4, one round.** Both rules ship together, so the pool is rebuilt once.

Defaults settled by the author, for the owner to override:

- No exemption for mates: 29 of 30 mate answers sit at a Maia probability of 60% and up, so there
  is no data on low-probability mates either way.
- 15% is the value agreed in principle for Personalized Puzzles after the tour (SEED-261221-h3p),
  and the break in the Threat Check data sits in the same place. A named constant in
  `threat_check_rules.py`.
- The probability is stored per graded line, so a later rule round can recompute a key's sum and
  move the cut without a new inference.
- D2 is checked first (it needs only the key); Maia runs only on the threat questions that remain.
- Unserved sequences of the old rules version: the existing regrade drops a sequence with a
  question that is no longer asked, then the pool is refilled. Served history keeps its key and
  its points.

## Why This Matters

One kind of threat question is failed by nearly everyone, at every rating, and it is the single
largest source of lost points in Threat Check. A solution that is hard to follow even with the
engine teaches nothing (owner, 2026-12-21).

**Definition of the class (from the stored key, `threat_check_questions.lines`):** a question with
verdict THREAT whose key lines hold no capture that pays on its own square (`pays = 0` on every
line of kind `threat`), no mate (`mate_ply` NULL), and a forced material win of one pawn at most
(`material <= 1`, engine-only threats with `material = 0` included).

## Measured, prod, 2026-12-17 to 2026-12-20

| Question type | Answers | Passed |
|---|---|---|
| Threat: a capture that pays on its square | 417 | 82% |
| Threat: no such capture, wins 2+ or mates | 60 | 53% |
| Threat: no such capture, a pawn at most or engine-only (the class) | 101 | 14% |
| No threat / unclear | 417 | 82% |

- **Flat across ratings:** 12%, 20%, 14%, 7% in the pool bands under 1000, 1000 to 1399, 1400
  to 1799, 1800+ (15 to 35 answers each). Capture threats rise from 74% to 89% over the same
  bands. A question that rating does not predict is not measuring a skill.
- **Answers:** 76 of 101 were "No threat", 14 the right arrow, 8 another arrow, 3 timeouts.
- **Owner:** passed 2 of 15. 7 of the 9 Disagree reports so far are on these questions (8 of
  the 9 reports are the owner's).
- **Cost under the rule of that time** (a wrong answer ends the sequence): they ended 84 of 390
  sequences (21.5%) and account for 31% of all lost points.
- **Prevalence in the rules-version-5 pool:** 656 of 3,335 threat questions (20%); 525 of 1,426
  prepared sequences (37%) contain one; 305 sequences (21%) end on one (the anchor question).

## Measured, prod, 2026-12-21

One-off over every threat answer on prod: 924 answers on 857 questions, 35 users, 2026-12-17 to
2026-12-21. Script and per-answer CSV: `temp/threat-check/maia-threat/` (gitignored;
`maia_threat.py`, read-only on prod, needs the `maia-inference` group). "Caught" is the result
CAUGHT (an accepted arrow on the key).

### Maia's probability of the key move predicts the solve rate

| Maia p(key move) | Answers | Caught | Answered "No threat" |
|---|---|---|---|
| under 5% | 30 | 7% | 67% |
| 5 to 15% | 39 | 8% | 69% |
| 15 to 30% | 49 | 27% | 43% |
| 30 to 60% | 178 | 38% | 46% |
| 60% and up | 628 | 78% | 15% |

- The gradient holds for the owner and for the other trainers, for lead and anchor questions, and
  in three level bands (under 1200, 1200 to 1599, 1600+).
- The null-move board is no problem for Maia-3: it reads the board only, no move history. This
  was the open point of the note of 2026-12-21 that this section replaces.
- A cut at 15% removes 69 of 924 threat answers (7.5%). They were caught 5 times (7%; Wilson
  upper bound about 16%), and 63 of the 69 are keys without a paying capture. Of the anchors 5.7%
  fall under the cut (19 of 336), of the lead threat questions 8.5% (50 of 588).

### The statistics compared

AUC for caught against not caught, in-sample, all 924 answers unless noted.

| Statistic | Stored today | AUC | Verdict |
|---|---|---|---|
| Maia p(key move), game's level | no, one inference per question | 0.82 | best single measure |
| The same at a fixed 2200 | no | 0.78 | worse than the game's level |
| Key class (mate, paying capture, search win 2+, one pawn, engine-only) | yes | 0.76 | complements Maia: 0.87 together |
| `game_flaws.maia_best_reply_prob` of the anchor blunder | yes, anchors only | 0.71 | the same move in the position after the blunder; the null-move measure scores 0.81 on the same 333 answers |
| Engine cost of the threat (`gain`) | yes | 0.64 | adds nothing once Maia is in |
| Rank of the key move in Maia's policy | no | 0.64 | weaker than the probability |
| `game_flaws.maia_played_prob` of the anchor blunder | yes, anchors only | 0.60 | weak |
| Maia probability of the line's second attacker move | no | 0.45 alone, 0.60 joint with the first move | no help, also not inside the class |

`win_depth` is 3 on every forced line, so it separates nothing.

### Maia does not explain the class

| Key | Answers | Caught |
|---|---|---|
| Mate | 30 | 60% |
| Paying capture | 624 | 79% |
| Search win, 2+ | 101 | 41% |
| Search win, one pawn (class) | 108 | 15% |
| Engine-only (class) | 61 | 15% |

Inside the class (169 answers), by Maia probability: under 15% caught 7% (44 answers), 15 to 60%
caught 12% (69), 60% and up caught 25% (56). Maia plays these moves because they are natural
moves, not because a human sees what they win. Engine cost, the follow-up move and the first-move
type (quiet, check, capture) do not separate the visible ones either. So the class needs its own
rule (D2); the Maia cut alone takes out only a quarter of it.

The class rate replicated: 14% on 101 answers (2026-12-20), 15% on 169.

### Score

Points of the questions only (3 for a threat, 1 otherwise), without the better-move point, on
1,618 answers (2026-12-21, later the same day). The sample includes answers from before Phase 283,
when a wrong answer ended the sequence.

| Step | Question score |
|---|---|
| Today | 66% (2,355 of 3,560) |
| Maia cut alone | about 70% |
| Class excluded alone | 75% |
| Class with both answers accepted, alone | 76% |
| Both rules (the decision) | about 77% |

The owner's target range is 60 to 75%. See "Open questions".

### Supply

Sequences prepared under rules version 7 on prod (1,200 pool, 82 own), class rule alone:

| | Pool | Own |
|---|---|---|
| Last question in the class | 21.4% | 14.6% |
| A lead question in the class | 23.2% | 20.7% |
| Any question in the class | 38.1% | 32.9% |
| Survives (last question not in the class, three questions left) | 72.8% | 79.3% |

The survival row ignores the played-through limit (`MAX_PLAYED_THROUGH_MOVES`) and the Maia cut.
Own games are the tight spot: about 13.5 of 100 own blunders build a sequence under rules version
6 (`reports/threat-check/supply-rules-2026-12-20.md`), which this would take to roughly 11.

### Maia cost

Not stored today. One inference per threat question, about 80 ms on one thread
(`maia_engine.full_policy`), next to a grading that runs several Stockfish searches. The backend
loads Maia at startup and runs the Threat Check preparation, so no worker and no new
infrastructure. One-off for the pool: about 3,200 threat questions in unserved sequences of rules
version 7, roughly five minutes on one core.

## The Idea

Do not ask a threat question that trainers cannot answer, by two rules (D1, D2).

Alternatives considered:

- **Grade the class as UNCLEAR** ("No threat" and the key arrow both score 1 point; the seed's
  first option). Set aside by the owner on 2026-12-21. It has the same score effect as exclusion
  (76% against 75%), still shows a solution nobody can follow, still presents the wrong keys in
  the class as the answer (report 12 of SEED-261220-d5g), pays the trainer who finds the move 1
  point instead of 3, and raises the share of questions on which "No threat" is accepted from 41%
  to 52% (exclusion: 46%). Its one advantage is that it costs no sequences.
- **Narrow rules that remove only the wrong keys** (SEED-261220-d5g, candidates 2 and 3). They
  touch about 50 of 1,051 threat keys and leave the keys that are right and invisible. Candidate 2
  (engine-only keys) lies inside the class and is covered by D2; see "Related".
- **Only protect the last question** (do not build a sequence that ends on a class question). The
  lead questions of the class would still be asked.
- **Keep one-pawn wins by a paying capture as threats.** This is the decision: D2 excludes only
  keys without a paying capture.
- **A stored proxy instead of a new Maia pass** (`maia_best_reply_prob`). Anchors only, and
  clearly weaker (0.71 against 0.81).

What exclusion gives up: a few threats in the class are right and teachable (Bf6 in report 4 of
SEED-261220-d5g). No statistic tested here separates them from the rest.

## Open questions

- **Score level.** Both rules together land at about 77%, just above the owner's 60 to 75%. The
  estimate is rough (no better-move point, part of the sample from before Phase 283). Read the
  real Score % of the first week after this ships; if it sits above 75%, a counterweight is the
  owner's call. Phase 283 AC-16 (Score % of the first week after that release) is the baseline.
- **The cut value.** The buckets under 15% hold 69 answers. After the cut no new answers arrive
  below it; the 15 to 30% bucket (27% caught on 49 answers) is the one to watch with the stored
  probabilities.
- **Own supply.** Measure the two rules with `scripts/threat_check/measure_supply.py` before the
  release (estimate above: about 11 of 100 own blunders).
- **"No threat" questions** have no difficulty measure. Not looked at.

## Constraints

- Both rules change which positions are asked, so the rules version is bumped by hand
  (`THREAT_RULES_VERSION`), and `tests/services/test_threat_rules_version.py` pins the registry.
- `threat_check_anchor_rejections` carries no rules version. An anchor that only these rules turn
  down must not become a permanent rejection, or a later change of the cut cannot bring it back.
- The regrade grades from stored engine answers and holds no Maia value, so the unserved sequences
  need the one-off Maia pass before they can be judged under D1.
- `trainRules.ts` says a threat is to "win material or give mate". With engine-only keys no longer
  asked the copy fits better than today; check it at promotion.

## Queries

The classification runs on the stored key alone:

```sql
SELECT q.window_id, q.idx,
       COALESCE(bool_or((l->>'pays')::int > 0), false) AS paying_capture,
       COALESCE(bool_or((l->>'mate_ply') IS NOT NULL), false) AS mate,
       COALESCE(max((l->>'material')::int), 0) AS material
FROM threat_check_questions q
LEFT JOIN LATERAL jsonb_array_elements(q.lines) l ON l->>'kind' = 'threat'
WHERE q.verdict = 2
GROUP BY 1, 2;
```

The question board of an answer: `start_fen` plus the first `ply - first_ply` moves of
`move_ucis`, then `threat_grader.null_move_board`.

## Related

- SEED-261220-d5g (Disagree report triage): candidate 2 falls inside the class and is covered by
  D2. Candidate 3 is covered where the win is one pawn; search-only wins of 2+ under the cost bar
  stay open there, as do candidate 4 (delay of a delay) and the solution copy of report 11.
- SEED-261221-h3p (easy first puzzles): the same Maia measure and the same 15% in Personalized
  Puzzles.
- SEED-261220-e4v (regrade in place): the mechanism that judges the unserved sequences again.
- Phase 283 (`.planning/phases/283-threat-check-play-through/`): sequences are played through.
