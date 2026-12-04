---
id: SEED-261204-d7q
status: dormant
planted: 2026-12-04
planted_during: the fix for the canary b warning of 2026-12-04 (duplicate analyses written over a completed game), second independent review
trigger_when: Owner picks it up. A second canary b warning whose game has an eval_jobs row created after its completion stamp is the signal that it matters in practice
scope: Small, backend plus one frontend check. Decide what a tier-1 job on an already analysed game means, then make the enqueue and the submit agree. No engine work, no data migration
---

# SEED-261204-d7q: a tier-1 job on an already analysed game is still applied on top

Since 2026-12-04 `apply_full_eval` discards a result that repeats finished work
(`eval_apply.DUPLICATE_SUBMIT`): a tier-3 result for a game that is already done, and a job
result when the game was completed after the job was created. One case is left open on
purpose, because closing it needs a decision.

## Why This Matters

- A job created AFTER the game was completed is treated as a requested re-analysis and is
  applied on top of the finished game. That is the pre-fix behaviour for this case. It can
  do the damage the fix removed elsewhere: another analysis's evals make a new flaw, its
  own search of the flaw's node-0 position failed, Path B charges an attempt but the game
  stays stamped, and tier 4 writes a permanent `[]` for the line.
- "Created after completion" does not mean "the user asked for a re-analysis". The second
  review (2026-12-04) reproduced both ways to get there without that intent:
  1. A stale Analyze click. `POST /imports/eval/tier1/{game_id}` (`app/routers/imports.py`)
     has no done check, and the library query has a 5-minute staleTime with no refetch on
     focus. Tier 3 completes the game, the card still shows it as not analysed, the user
     clicks Analyze, and the job is created after the stamp.
  2. A race of a few tens of milliseconds: an enqueue that starts between the Python
     completion stamp and the submit's commit sees the game as not done, yet gets
     `created_at > done_at` (measured: 46 ms).
- Expected size: about 25 tier-1 jobs a day on prod (2026-11-20 to 2026-12-04), an unknown
  share of them on analysed games. The damage also needs a failed search that coincides
  with a new flaw; for tier-3 duplicates that was 1 line in 2,667 games. So this is rare,
  and canary b in `bin/health_check.sh` reports it when it happens.

## The Idea

No caller expresses re-analysis intent today except the admin route
(`POST /admin/eval/enqueue-tier1/{game_id}`). Two ways to make the rule simple:

1. **A done game is never written over.** Drop the creation-time branch in
   `_repeats_finished_work`: any result for a done game is discarded and its job completed.
   The user enqueue refuses a done game (as the paste flow already does with
   `already_analyzed`). A real re-analysis clears the completion stamps first, as
   `resweep_holed_games` does, so the game is pending and visibly "being analysed" again.
2. **Keep re-analysis by job, but make the hold real.** A job result that cannot stamp
   (Path B) on an already stamped game clears the stamps, so the game is pending until the
   job's next round, and tier 4 cannot turn the open line into `[]` in between.

Recommendation: 1. It removes a branch instead of adding one, and it matches what the
frontend means by Analyze.

## Open Questions

1. Should the admin enqueue keep working on analysed games (then it clears the stamps), or
   only on pending ones?
2. What should the user enqueue answer for a done game: a new status
   (`already_analyzed`, needs the generated frontend type) or `already_queued`?
3. While a re-analysis is pending, does the game drop out of "X of X analysed" and the
   flaw views? Clearing `full_evals_completed_at` does that today for resweep games.
4. Related waste, not damage: a pending job is not completed by its own Path A (the stamp
   only matches `leased`), so a swept job costs one more full analysis before it is
   discarded. Completing every active job of the game at the stamp would remove it.
5. No early exit for job duplicates in `_apply_atomic_submit`: classification and the Maia
   work run before the discard under the lock. An optimisation only.

## Related

- Phase 271 (`.planning/phases/271-lease-skip-fix-and-repair/PLAN.md`, section 6, entry of
  2026-12-04) and F-5 there: tier-3 picks are not exclusive. An ephemeral TTL lease for
  tier 3 would remove most duplicates at the source and save the engine work; the discard
  stays useful as the safety net.
- SEED-261202-k8r (the lease skip fix this follows).
