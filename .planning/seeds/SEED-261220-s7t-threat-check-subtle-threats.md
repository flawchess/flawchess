---
id: SEED-261220-s7t
status: dormant
planted: 2026-12-20
planted_during: first look at Threat Check user data, three days after launch (390 judged sequences, 995 answers, 30 users, 2026-12-17 to 2026-12-20)
trigger_when: The owner picks it up, or after the sequence rule is settled (a wrong answer ends the sequence, or the sequence is played through), so the regrade is judged against the score level that rule produces
scope: Grader verdicts and anchor selection of Threat Check (`threat_grader.py`, `threat_check_rules.py`, `threat_check_windows.py`), a rules version bump and a pool refill. No UI change beyond copy
---

# SEED-261220-s7t: subtle threats that nobody draws

**Status 2026-12-20:** dormant. The sequence rule is settled first, in Phase 283 (sequences are played
through, `.planning/phases/283-threat-check-play-through/`). Read this seed again with the Score %
of the first week after that release (Phase 283 AC-16).

See also SEED-261220-d5g: the first twelve Disagree reports read position by position. It answers
part of "What the 14 right arrows saw" below (some of these keys are wrong, others right and only
hard) and holds two narrower rule candidates than option 1.

## Why This Matters

One kind of threat question is failed by nearly everyone, at every rating, and it is the single
largest source of lost points in Threat Check.

**Definition (from the stored key, `threat_check_questions.lines`):** a question with verdict
THREAT whose key lines hold no capture that pays on its own square (`pays = 0` on every line of
kind `threat`), no mate (`mate_ply` NULL), and a forced material win of one pawn at most
(`material <= 1`, engine-only threats with `material = 0` included).

## Measured, prod, 2026-12-17 to 2026-12-20

| Question type | Answers | Passed |
|---|---|---|
| Threat: a capture that pays on its square | 417 | 82% |
| Threat: no such capture, wins 2+ or mates | 60 | 53% |
| Threat: no such capture, a pawn at most or engine-only (this seed) | 101 | 14% |
| No threat / unclear | 417 | 82% |

- **Flat across ratings:** 12%, 20%, 14%, 7% in the pool bands under 1000, 1000 to 1399, 1400
  to 1799, 1800+ (15 to 35 answers each). Capture threats rise from 74% to 89% over the same
  bands. A question that rating does not predict is not measuring a skill.
- **Answers:** 76 of 101 were "No threat", 14 the right arrow, 8 another arrow, 3 timeouts.
- **Owner:** passed 2 of 15. 7 of the 9 Disagree reports so far are on these questions (8 of
  the 9 reports are the owner's).
- **Cost under the current rule** (a wrong answer ends the sequence): they ended 84 of 390
  sequences (21.5%) and account for 31% of all lost points.
- **Prevalence in the rules-version-5 pool:** 656 of 3,335 threat questions (20%); 525 of 1,426
  prepared sequences (37%) contain one; 305 sequences (21%) end on one (the anchor question).

## Idea

Stop asking for these as threats. Options seen so far, none decided:

1. Grade them as UNCLEAR: "No threat" and the key arrow are both accepted, for 1 point.
2. Keep one-pawn wins by a paying capture as threats (63% pass, a hanging pawn is visible), and
   raise the bar only for wins that start with another move.
3. For the anchor: do not prepare a sequence whose last question is such a threat, so no sequence
   ends on an either-way question. Costs supply (21% of today's sequences).

## Open questions

- **Score level.** With sequences played through regardless of mistakes, the estimated score is
  about 67 to 69%. Option 1 on top of that gives about 77%, above the owner's target range of 60
  to 75%. The regrade is then a fairness fix, not a score fix, and may need a counterweight.
- **What the 14 right arrows saw.** Are some of these threats visible after all (a fork, a
  discovered attack) and others pure engine lines? A split by `win_depth` and by engine-only
  against forced material, on more data, would show whether the definition should be narrower.
- **Owner's earlier call:** "clean pawn wins are threats" (the comment on `THREAT_MIN_MATERIAL`).
  This seed narrows that for wins that do not start with a paying capture; the owner has not
  confirmed it.
- **Sample:** three days, 30 users. Re-read the table before deciding.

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
