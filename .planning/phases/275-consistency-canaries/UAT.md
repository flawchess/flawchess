# Phase 275: legs that stay open after the merge

## AC-12: the first weeks of readings (with the Phase 272 reset, due about 2026-12-18)

The thresholds of k, l and m are set from one reading (2026-12-06). In the same sitting as
Phase 272's AC-12, from `temp/health/<date>.snapshot.txt`:

1. The zero-tolerance lines (k on the day, the two l tag lines, m) stay at 0 if they stayed
   at 0. A day with a WARN is a finding to explain first, not a reason to raise the value.
2. "l flaws that walk into a forced mate WITH a mate tag" has a minimum of 60% against one
   reading of 81% (engine) and 76% (older engine). Set it from the observed range.
3. "k games with one of the three" on the older engine sample warns above 2% against an
   expected 0.34% (the June leftovers; first reading at one in 500: 4 of 2,013, 0.20%).
   With about 2,000 games a day, 2 to 14 games is the expected range. Lower the value after
   a repair of the June games, or if the range stayed well below 2%.
4. The two `l` tag lines of the lichess-eval populations print info (expected about 0.8%,
   22 of 2,906 in 14 days): give them a share threshold if the readings are stable.
5. Read the `Time:` line of the k, l, m block on several days. The slice is cold every day
   (10.4 s at one in 500 on 2026-12-06, the whole section 16 s against a budget of 300 s).
   The modulus is held at 500 by the buffer cache, not by time: lower it only after a look
   at the cache hit ratio on a morning (`/db-report`), raise it if the block goes far over
   30 s.
6. Lichess-eval position lines (second cut). They read `low n` on a day with few such games
   (76 games on 2026-12-06: 3,904 eval rows against a floor of 20,000, 53 resignations
   against 100). Decide from the snapshots how often they are judged at all, and whether
   the floors for this population should be lower. The `e` threshold of 0.2% stands against
   one reading of 0.011% over 7 days.
7. p (best-move rows): "stamped games without a best-move row" was 3.7% on the day and 2.8%
   over 7 days, short games. Give it a maximum from the observed range, or a second line
   for games of 30 plies and more (0.7% over 7 days). "Rows that cannot be" read 0 of
   16,208: make it zero tolerance if it stayed at 0.
8. q (endgame entry): 128 flaws at the entry against 162 and 149 on the two plies after it
   (1,279 entries). Give it canary c's form (entry below half of the mean of its
   neighbours, from 200 entries on) if the ratio stayed near the first reading of 0.82.
9. n and o are zero tolerance from one reading of 0, taken with every queue empty. A day
   with a WARN is a finding to explain first. Read the "waiting for another round" line on
   mornings with a backlog: it shows how many queued games keep earlier results, and
   whether the 25% rule (`CANARY_ANALYSED_MIN_EVAL_PCT`) ever puts one of them on a judged
   line. If "full-eval stamp without the entry stamp" warns on a game imported minutes
   before the check, give that line an age condition.
10. Remove "PROVISIONAL" from the constants block and commit the reset.

## Owner's call, not a leg

- The June-2026 games whose flaw rows do not follow from their evals (DATA-GAPS, "Known gaps
  without a repair"): repair or leave. The older k lines print them as info every day.
