---
id: SEED-261206-c9k
status: dormant
promoted_to: Phase 275 (first cut only: canaries k, l, m and the daily slice of older games)
promoted: 2026-12-06
planted: 2026-12-06
planted_during: owner question after canaries a to j had caught three defects in four days ("any holes we should cover with additional canaries?"), audit of DATA-GAPS.md against bin/health_canaries.sql
trigger_when: The rest (see "Not built yet") when the owner picks it up, or when a defect is found by hand that one of the listed checks would have caught. Thresholds of k, l and m after about two weeks of readings, together with the Phase 272 reset
scope: SQL in bin/health_canaries.sql, constants in bin/health_check.sh, reading rules in the morning prompt, seeded-row tests. No app code, no migration
---

# SEED-261206-c9k: canaries for values that contradict each other, and for old games

**Status 2026-12-19:** both cuts of Phase 275 are live. Open: items 6 to 10 under "Not built yet".

First cut promoted 2026-12-06 to Phase 275 (`.planning/phases/275-consistency-canaries/`). The
decisions and acceptance criteria of what was built are in that phase's CONTEXT.md. This seed
keeps the audit and the checks that were measured and not built.

## Why This Matters

Canaries a to j (Phases 271 and 272) answer "is a value there" for engine games analysed in
the last 24 hours. The audit of `.planning/DATA-GAPS.md` on 2026-12-06 found three kinds of
hole:

- **Values that contradict each other.** A flaw row can disagree with the evals it was
  derived from, a mate tag with the mate score, a lichess eval with its PGN. Incidents 21, 19
  and 16 had "Daily canary: none" for that reason.
- **Writes to old games.** Every window keys on `full_evals_completed_at` or `imported_at`.
  Repair scripts, retags and the tier-4 lottery do not move those stamps, so a run that
  rewrites 465k games is unread.
- **Lichess-eval games.** Several lines are engine-only. About 600 non-guest lichess-eval
  games are analysed a day (not the "about 6" Phase 272 assumed), so their lines would meet
  the floors daily.

## Built in Phase 275

| Canary | Check | Reading on prod, 2026-12-06 |
|---|---|---|
| k | the classifier's rule in SQL on the stored evals, against `game_flaws` | 0 of 17,780 engine flaws, 0 of 320 lichess-eval flaws |
| l | a mate tag against the mate score of the position its line starts from, and its depth | 0 of 1,436 allowed and 0 of 573 missed tags; 81% of mate flaws carry a tag |
| m | every stored eval of a lichess-eval game against the `[%eval]` comment of its move in the PGN | 0 of 4,217 |
| older sample | the same three on a daily slice of all analysed games, by `id` modulo the day number. One in 3,000 in the first cut, one in 500 since the second (the owner raised the time budget of the canary section to 300 s) | first cut: 339 engine and 36 lichess-eval games, all lines quiet |
| lichess-eval a, e, i, j.1, j.3 | the position-row checks on games whose evals came from lichess (second cut) | 0 of 4,229 best moves missing; e, j.1 and j.3 `low n` on a day with 76 such games |
| n | game rows whose columns cannot go together, on every game: results of an analysis (later stamps, accuracy, counts) on a game without evals, the full-eval stamp without the entry stamp, the time-control bucket against the duration rule, a drawn checkmate (second cut) | 0 of 1,171,919 on every line |
| o | a lichess import with an `[%eval]` in the PGN and no `lichess_evals_at` (second cut) | 0 of 1,017 (guests included) |
| p | best-move rows of the games that pass stamped: shown, not judged (second cut) | 99 of 2,681 stamped games without a row, 0 of 16,208 rows impossible |
| q | flaws at the first row of an endgame span against the two plies after it: shown, not judged (second cut) | 128 at the entry, 162 and 149 after it, of 1,279 entries |

Findings on the way:

- June-2026 games hold flaw rows that do not follow from their evals (7 of 2,045 sampled
  engine games, 5 of 681 in another sample). Registered under "Known gaps without a repair"
  in DATA-GAPS.md. A re-derive of the flaws of those games would be the repair.
- The unrepaired benchmark DB fails l by hand: 11 of 251 allowed mate tags in a 1-in-300
  sample, all depth 11 on a 12-ply line (incident 21).
- Two old prod tags have a depth that is right and is not 2 x distance - 2: the stored line
  is a whole mate shorter than the score says. The rule accepts the last ply of a line that
  ended before the 12-ply cap.
- 39 of 307,232 lichess evals in 7 days differed from the PGN only because the import clamps
  centipawns at 10,000. The check clamps both sides (rows from before the clamp hold the raw
  value).
- The mate-tag rule does not hold for lichess-eval games, where the score is lichess's and
  the line is ours: 22 of 2,906 mate tags fail it in 14 days on prod. The two tag lines
  print info for those games.
- The review reproduced a detector defect: in a lichess-eval game a mate tag can be booked
  for the side that is being mated (`detect_generic_mate` fires on any line ending in mate;
  dev game 437167, ply 135). Registered in DATA-GAPS "Known gaps without a repair".

## Not built yet (measured 2026-12-06, read-only on prod)

Items 1 to 5 of the first list (the incident-6 line, lichess-eval lines for a, e and j, the
endgame-entry line, impossible stamps and leaked columns, the `game_best_moves` fill) were
built in the second cut of Phase 275 on 2026-12-06, after the owner raised the time budget.
The best-move question is answered: stamped games without a row are short games (7 days:
907 of 31,956, median 13 plies against 61), so a share of about 3% is expected.

6. **Hole rate per worker.** The morning prompt says "check whether they share a worker" and
   no game records its worker. `worker_heartbeats` has lifetime counters: four workers at 12
   to 25% holes, six at 2 to 6%, the four big boxes under 0.01%. One column in the existing
   workers block.
7. **The same checks as the exit gate of a repair script.** k, l and m run unchanged on any
   set of game ids; a repair could run them on what it touched.
8. **Benchmark DB on demand** (reopens Phase 272 D-03). k and l ran there unchanged. Running
   them before each `/benchmarks` regeneration is cheaper than a daily check.
9. **Games never fetched** (incident 2; reopens Phase 272 D-07). No SQL proxy exists; only a
   sampled API check (the archive list of a few users a day) would see it.

## Checked, not worth a canary

- **Herring pool against flaws:** 791 of 4,999 rows have a flaw at their ply, which is the
  base flaw rate.
- **Drills and Blunder Check windows:** 1 of 7,398 drill items has no flaw row, 0 of 2,000
  windows lack their blunder. One query after the lease repair finishes is enough.
- **User colour against the username:** 390 chess.com games do not match the user's current
  name, from 2 users who renamed.
- **`phase = 2` without `endgame_class`:** 40 rows in 48 h, unexplained. Needs one look
  before it can be a line.

10. **Fix the mate tag for the mated side** (see the finding above): pass the solver's
    colour into the generic mate detector, then retag the lichess-eval mate tags that sit on
    a centipawn score. Small; needs a count on prod first.

## Open decisions for the rest

1. Settled 2026-12-06: items 1 to 5 were all built (the owner's go-ahead, with the time
   budget raised to 300 s); 3 and 5 as lines without a verdict.
2. Whether the older sample should also run the Phase 272 checks (d, e, f). Recommendation:
   f only (the June count mismatches are the known case), once the June games are repaired
   or the line would warn from day one.
3. Sample size. Settled 2026-12-06 at one in 500 (about 2,300 games, 10 s). Time would
   allow one in 100; the limit is the buffer cache (about 136 kB of pages a cold game against
   2 GB of `shared_buffers`). Revisit after a week of `Time:` lines.
4. Thresholds for p and q after a week of readings (UAT.md of Phase 275).
