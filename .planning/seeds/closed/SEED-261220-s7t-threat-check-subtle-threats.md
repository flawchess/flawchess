---
id: SEED-261220-s7t
status: closed
closed: 2026-12-24
promoted_to: Phase 285
promoted: 2026-12-21
planted: 2026-12-20
planted_during: first look at Threat Check user data, three days after launch (390 judged sequences, 995 answers, 30 users, 2026-12-17 to 2026-12-20)
trigger_when: The owner promotes it. The design is decided (2026-12-21); nothing else is waited for
scope: Medium, one phase and one rule round. A stored Maia probability per graded line (migration), two exclusion rules in the Threat Check preparation (`threat_check_rules.py`, `threat_check_windows.py`, `threat_check_prep.py`, the regrade), a rules version bump, a one-off Maia pass over the unserved sequences and a pool refill. No UI change expected beyond a copy check
---

# SEED-261220-s7t: threat questions nobody can answer are not asked

Promoted: 2026-12-21 to Phase 285 (`phases/285-threat-check-question-exclusions/`, branch `phase/285-threat-check-question-exclusions`).

**Status 2026-12-21:** implemented as Phase 285 and merged to `main` the same day (not yet released; measurements and evidence in the phase's `SUMMARY.md`). Promoted to Phase 285 the same day; the design was decided in an explore
session before that (see "Decided"). The seed started on 2026-12-20 as "subtle threats that nobody draws" with a regrade
as the leading idea; the owner chose exclusion instead and added a Maia cut. Later the same day the
exclusion was narrowed from the whole class to its engine-only half (D2).

**Closed 2026-12-24:** released 2026-12-21 in #571, prod pool regraded and refilled the same day (Phase 285
UAT L-1). What is left moved out of this seed: the one-pawn wins, the 15 to 30% Maia bucket and the missing
difficulty measure for "No threat" questions to SEED-261220-d5g; the Score % read (on or after 2026-12-28) is
Phase 285 UAT L-3.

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
- **D2, engine-only keys.** A threat question is not asked when its key holds no capture that pays
  on its own square, no mate and no forced material win (`material = 0` on every line of kind
  `threat`): the key is there by the engine test alone. One-pawn wins found by the material search
  stay asked when they pass the Maia cut, so the owner's earlier call "clean pawn wins are
  threats" (the comment on `THREAT_MIN_MATERIAL`) stands.
  History: first decided for the whole class under "Why This Matters" (one-pawn wins included),
  then narrowed on the author's revised recommendation, which the owner accepted. Reasons under
  "The two halves of the class".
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
(`material <= 1`, engine-only threats with `material = 0` included). D2 excludes the engine-only
half of it; the one-pawn half is an open question.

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
type (quiet, check, capture) do not separate the visible ones either. So the Maia cut alone takes
out only a quarter of the class; its engine-only half gets its own rule (D2).

The class rate replicated: 14% on 101 answers (2026-12-20), 15% on 169.

### The two halves of the class

The answers do not separate them. After the Maia cut:

| Key | Answers | Caught | Answered "No threat" |
|---|---|---|---|
| Search win, one pawn | 74 | 19% (14) | 64% |
| Engine-only | 51 | 16% (8) | 71% |

What separates them is kind and cost:

- **Engine-only:** the solution has no material win and no mate to show, which contradicts the
  rules text ("win material or give mate"). All three Disagree reports on engine-only keys (12,
  13, 14 in SEED-261220-d5g) were justified. Against that: on the first label sheet the owner
  called six of seven engine-only keys threats, so some are real.
- **One pawn:** five of the six reported keys held up under a deep search, and the solution shows
  a concrete pawn win. Excluding them would end the answers on them, and there is a hint of a
  teachable part: after the cut, one-pawn wins with an engine cost of 0.30 or more are caught 35%
  (6 of 17), those below 14% (8 of 57). Far too few answers for a rule.
- **Still weak:** the one-pawn solve rate does not rise with the level (24%, 21%, 10% under 1200,
  1200 to 1599, 1600+, on 21 to 28 answers each), and the owner disputed two right keys himself
  (f5 and Bf6, reports 1 and 4).

### Score

Points of the questions only (3 for a threat, 1 otherwise), without the better-move point. The
sample includes answers from before Phase 283, when a wrong answer ended the sequence.

| Step | Question score |
|---|---|
| Today | 66% (2,355 of 3,560 on 1,618 answers) |
| Maia cut alone | about 70% |
| Maia cut and engine-only (the decision) | about 73% |
| Maia cut and the whole class | about 77% |
| Whole class excluded, without the Maia cut | 75% |
| Whole class with both answers accepted, without the Maia cut | 76% |

The owner's target range is 60 to 75%.

### Supply

Sequences prepared under rules version 7 on prod (1,200 pool, 86 own), without the Maia cut:

| | Pool | Own |
|---|---|---|
| Last question engine-only | 9.9% | 8.1% |
| Last question a one-pawn win | 11.5% | 7.0% |
| Survives D2 (last question not engine-only, three questions left) | 87.6% | 88.4% |
| Would survive the whole class excluded | 72.8% | 79.1% |

The survival rows ignore the played-through limit (`MAX_PLAYED_THROUGH_MOVES`) and the Maia cut.
Own games are the tight spot: about 13.5 of 100 own blunders build a sequence under rules version
6 (`reports/threat-check/supply-rules-2026-12-20.md`), which D2 would take to roughly 12.

### Maia cost

Not stored today. One inference per threat question, about 80 ms on one thread
(`maia_engine.full_policy`), next to a grading that runs several Stockfish searches. The backend
loads Maia at startup and runs the Threat Check preparation, so no worker and no new
infrastructure. One-off for the pool: about 3,200 threat questions in unserved sequences of rules
version 7, roughly five minutes on one core.

## The Idea

Do not ask a threat question that trainers cannot answer, by two rules (D1, D2).

Alternatives considered:

- **Exclude the whole class, one-pawn wins included.** The first decision of 2026-12-21, narrowed
  the same day. It lands at a score of about 77%, above the owner's range, costs 21 to 27% of the
  sequences instead of 12%, removes keys that are mostly right, and ends the answers that could
  show which one-pawn wins are teachable. Open again under "Open questions".
- **Grade the class as UNCLEAR** ("No threat" and the key arrow both score 1 point; the seed's
  first option). Set aside by the owner on 2026-12-21. On the whole class it has the same score
  effect as exclusion (76% against 75%), still shows a solution nobody can follow, still presents
  the wrong keys as the answer (report 12 of SEED-261220-d5g), pays the trainer who finds the move
  1 point instead of 3, and raises the share of questions on which "No threat" is accepted from
  41% to 52% (exclusion: 46%). Its one advantage is that it costs no sequences.
- **Narrow rules that remove only the wrong keys** (SEED-261220-d5g, candidates 2 and 3). They
  touch about 50 of 1,051 threat keys. Candidate 2 (engine-only keys without anything concrete in
  the engine's line) is a subset of what D2 excludes; see "Related".
- **Only protect the last question** (do not build a sequence that ends on such a question). The
  lead questions would still be asked.
- **A stored proxy instead of a new Maia pass** (`maia_best_reply_prob`). Anchors only, and
  clearly weaker (0.71 against 0.81).

What D2 gives up: some engine-only keys are real threats by the owner's own labels (six of seven
on the first sheet). No statistic tested here separates them from the rest.

## Open questions

- **One-pawn wins.** They stay the weakest question type: about 9% of the threat questions after
  both rules, caught 19%, not rising with the level. Re-read them once the answers have roughly
  tripled (about 200 on one-pawn keys that pass the cut), with the stored Maia probability and the
  engine cost: does a part of them (cost 0.30 or more: 35% on 17 answers) hold up as teachable,
  and should the rest be excluded?
- **Score level.** Both rules together land at about 73%, inside the owner's 60 to 75%. The
  estimate is rough (no better-move point, part of the sample from before Phase 283). Read the
  real Score % of the first week after this ships. Phase 283 AC-16 (Score % of the first week
  after that release) is the baseline.
- **The cut value.** The buckets under 15% hold 69 answers. After the cut no new answers arrive
  below it; the 15 to 30% bucket (27% caught on 49 answers) is the one to watch with the stored
  probabilities.
- **Own supply.** Measure the two rules with `scripts/threat_check/measure_supply.py` before the
  release (estimate above: about 12 of 100 own blunders, before the Maia cut).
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

- SEED-261220-d5g (Disagree report triage): candidate 2 (engine-only keys) is covered by D2, which
  excludes more than it would. Candidate 3 (search-only wins under the cost bar) stays open there
  and bears on the one-pawn question above, as do candidate 4 (delay of a delay) and the solution
  copy of report 11.
- SEED-261221-h3p (easy first puzzles): the same Maia measure and the same 15% in Personalized
  Puzzles.
- SEED-261220-e4v (regrade in place): the mechanism that judges the unserved sequences again.
- Phase 283 (`.planning/phases/283-threat-check-play-through/`): sequences are played through.
