---
id: SEED-261220-e4v
status: closed
closed: 2026-12-24
planted: 2026-12-20
planted_during: the deploy of rules version 7 (the pin fix of SEED-261220-d5g), the second full rebuild of the prod pool on one day
trigger_when: Now (owner, 2026-12-20: "capture it as a seed and then implement it")
scope: Threat Check preparation and operator tooling. One nullable column on `threat_check_questions`, the search record in `threat_search.py`, a regrade service and script, the stale-window delete rule. No rule change, no rules version bump, nothing a trainer sees
---

# SEED-261220-e4v: regrade stored Threat Check windows instead of rebuilding the pool

**Status 2026-12-20:** implemented and merged to `main`, straight from this seed (no phase
folder: the owner asked for the implementation, not for a phase). Decisions, acceptance criteria,
the dev measurements and the review's outcome are below and are the record. Full pre-merge gate
green on the branch (8,474 backend and 7,749 frontend tests).

**Closed 2026-12-24:** released 2026-12-20 (#565) and used for the rule round of version 8 on
2026-12-21. The one follow-up, sequences held by prepared sessions, is SEED-261221-k4r.

## Why This Matters

Every rules version bump throws away all unserved windows. On prod that is the shared pool
(1,200 windows) and every trainer's prepared own windows.

- The pool is rebuilt from the operator's machine: 78 minutes at 8 workers on 2026-12-20, about
  9,900 engine searches, a third of them on candidates that are rejected. Twice that day
  (version 6, then version 7).
- Until the fill ends the pool is empty, and a trainer who starts a session makes the app refill
  their band on prod's CPU.
- Own windows are rebuilt on prod's CPU at the trainer's next visit.
- Round 7 changed 7 of 2,001 recorded keys. The rebuild searched every position again to arrive
  at the same key in 299 of 300 cases.

SEED-261220-d5g has three more rule candidates waiting, and each round costs the same again.

## The idea

The grader is pure Python on top of one search function, `SearchFn(board, multipv, deep)`
(`app/services/threat_search.py`). A rule round that changes only the logic reads the same engine
answers. `scripts/threat_check/measure_rules.py` already regrades the 2,001 recorded questions
without an engine.

So: store the engine's raw answers with each question, and after a rule round grade the stored
windows again from them. The engine is asked only where the new rules want a search the old ones
did not make.

## Decisions

- **D-1 What is stored.** Per question, the searches its grading consumed: position (FEN),
  MultiPV count, node budget, and the returned lines (cp, mate, pv). A new nullable JSONB column
  `threat_check_questions.evidence`, deferred in the ORM so no serving query loads it. NULL = a
  question stored before the column existed.
  - Why per question: a regrade is per question, and the anchor's question decides the window.
  - Why the node budget is in the lookup key and not the `deep` flag: a round that changes a
    budget then misses on every lookup and searches again, with no special case.
  - Size: about 1.5 KB per question, 6 KB per window, 7 MB for the prod pool.
- **D-2 Where it is recorded.** Inside `grade_question`: it wraps the injected search in a
  recorder and returns the records on `GradedQuestion.evidence`. Every caller gets it, stub
  graders in tests keep working (the field defaults to empty).
- **D-3 A regrade is `grade_question` on a search that answers from the records** and falls back
  to the real engine on a miss. The records written back are the ones the new grading consumed.
  The stored `es_before` is passed in, so the position search is not repeated.
- **D-4 What a regrade does to a window** that no session references (the set the app deletes
  today):
  - every question still grades and the anchor is still executed by the game's reply: key, lines,
    evidence and rules version are updated in place;
  - a question is no longer asked (in check, ES outside the band, the material search's node
    cap) or the anchor no longer holds: the window is deleted, and the anchor is recorded as
    rejected when its verdict says so, as the builder does;
  - its game is gone: deleted (it can never be served);
  - a search failed: nothing is written, the window stays stale for the next run.
- **D-5 A window some session references keeps its key** (Phase 282 D-11: served history is never
  regraded, and `points_possible` was frozen from the verdicts when the session was composed). It
  is graded in memory. With the same verdict, key and smaller threats on every question it gets
  the new rules version (and evidence where it had none) and is served again; otherwise it stays
  as it is, as today.
  - Accepted leftover: a changed window held only by a prepared session becomes unreferenced when
    that trainer's next visit drops the session. It then waits, unserved, for the next regrade
    run. Its anchor stays blocked meanwhile. With 7 changed keys in 2,001 this is a handful.
- **D-6 The app no longer deletes regradable windows.** `delete_stale_unserved_windows` deletes
  an unreferenced window only when its version is below `THREAT_REGRADE_FROM_VERSION` (new
  constant, 7) or above the app's own. A round whose windows should be built anew (it changes
  which positions a window asks, such as the lead walk) raises the constant to the new version,
  and everything behaves as before this seed.
- **D-7 The regrade is an operator script, not app code**: `scripts/threat_check/
  regrade_windows.py`, same guards as `fill_pool.py` (deployed checkout, no newer rules in the
  database), local engine, prod's CPU stays free. Dry run by default: read-only connection, no
  engine, evidence only, and it reports how many windows regrade from evidence alone, how many
  keys change and how many need the engine.
  - Not built: a lazy regrade inside the app's preparation. The material search is pure Python
    (about 75 ms a question) and 1,200 windows would hold prod's API process for minutes.
- **D-8 Order after a rule round: deploy, regrade, then fill.** A stale window still blocks its
  anchor, so a fill before the regrade would build a second pool beside the first.
  `fill_pool.py --execute` refuses while unreferenced pool windows wait for a regrade
  (`--skip-regrade-check` overrides it, for a window the regrade cannot decide).
- **D-9 Windows stored before the column** (the whole version 7 pool of 2026-12-20) have no
  evidence. A regrade searches them again, which costs the window searches without the rejected
  candidates, and stores the evidence. `--backfill` does that for windows of the current version,
  so the next round already runs from evidence.
  - A backfill never changes a key of the current rules (the app may be composing a session from
    the window at that moment). Where the fresh search arrives at another key, nothing is
    stored, and the window is searched again by the next round's regrade, which may then write
    over it. On dev 4 of 18 such windows did not reproduce (see the measurements).
- **D-10 The grader's Python runs on processes in the script.** The material search is pure
  Python and holds the GIL for about a quarter of a second per question, so the first version of
  the script took 1.2 s a window on one core. `grade_question` takes an executor for its
  CPU-bound work; the app passes none and keeps its threads.

## What it does not cover

- A change to the search itself (node budget, MultiPV count): every lookup misses, the regrade
  searches everything again. Still cheaper than a rebuild (no rejected candidates, no barren
  sampling rounds), and the supply is kept.
- A change to which positions a window asks: raise `THREAT_REGRADE_FROM_VERSION` (D-6).
- An engine upgrade changes no rules version today and is not addressed here.

## Acceptance criteria

1. A window the app or `fill_pool.py` builds stores evidence on every question; the serving
   queries do not load it. (Tests: prep build, deferred column.)
2. Grading a question again from its stored evidence gives the same verdict, key and lines and
   asks the engine nothing. (Test: round trip with a counting stub search.)
3. An unreferenced window of an older version at or above the floor survives a preparation and is
   not served; below the floor it is deleted as before. (Tests on the delete rule.)
4. The regrade updates an unreferenced stale window in place under the current version, deletes
   one whose anchor no longer holds and records the rejection, leaves one untouched when a search
   fails. (Service tests.)
5. A referenced stale window with an unchanged key is restamped and served again; with a changed
   key it keeps key, lines and version, and the points of the session that holds it do not move.
   (Service tests.)
6. A dry run writes nothing and starts no engine. (Script test on a read-only connection.)
7. `fill_pool.py --execute` refuses while unreferenced regradable windows exist. (Script test.)
8. On the dev database: build a pool with evidence, write an older version onto it, regrade, and
   every key comes back identical with zero searches. (Manual check, numbers in this seed.)

## Measurements (dev database, 2026-12-20, real engine)

Scripts and logs: `temp/threat-check/regrade/` (gitignored). The prod pool fill was running on
the same machine with 8 engines.

- 30 pool windows built by `fill_pool.py --db dev` with the new code: 119 questions, 144 stored
  searches, 727 bytes of evidence per question on average (about 3 KB a window, 3.5 MB for the
  prod pool, half of the D-1 estimate).
- Graded again from evidence alone, no engine, read-only: 119 of 119 keys the same, 119 of 119
  line lists the same (floats to 4 digits), 0 searches missing (`dev_roundtrip.py`).
- AC-8, through the script's `regrade` (`dev_stale_regrade.py`): the 30 windows set to version 6
  with the floor lowered for the process, then regraded with no engine. 30 of 30 back at version
  7, every key identical, 144 searches answered from evidence. 9.6 s with 8 processes, so about
  6 to 7 minutes for 1,200 windows. On one core it was 35.7 s.
- The miss path with the real engine: 18 leftover dev windows of version 6 without evidence, all
  held by sessions, 87 searches. 14 confirmed (same key, restamped, evidence stored), 4 kept (3
  with another key, 1 whose anchor the fresh search no longer confirms). So a fresh 400k-node
  search does not reproduce about one stored window in five. Stored evidence takes that noise
  out of a rule round: what changes is what the rules changed.

## Prod backfill (2026-12-20, after release #565)

`regrade_windows.py --db prod --execute --backfill --workers 8`, log in
`temp/threat-check/regrade-backfill-prod-2026-12-20.log` (gitignored): 1,207 windows of rules
version 7 without evidence, 5,925 searches, 746 s, exit 0.

- 985 confirmed: the fresh search arrives at the stored key, evidence stored. The next rule
  round grades these without the engine.
- 222 kept as they are (18%): 195 where the fresh search gives another key (217 questions), 27
  where it no longer confirms the anchor or a question. Their keys stand; they have no evidence
  and are searched again by the next round's regrade.
- Checked afterwards with two dry runs: a backfill finds exactly those 222, and the pool fill
  finds no cell short.

## Independent review (2026-12-20, fresh context) and what came of it

Fixed:

- **Bug: a question at exactly +4.5 was dropped by every regrade.** `es_before` is a REAL column
  and the band's upper edge comes back a hair above itself. `stored_es` reads a value within the
  column's rounding of an edge as the edge. Regression test with the real grader through the
  database (`test_threat_check_regrade_real_grader.py`); it fails without the fix.
- The "a session holds it" check under the row lock is a statement of its own now: read together
  with the row, it could answer from the snapshot of before a lock wait.
- One window that raises no longer ends the run: it is named, left as it was, and the exit code
  is 1 after the summary.
- Own windows their trainer has started are not regraded at all (history, served once). Without
  this every run would have searched the whole served history again.
- The fill's guard counts pool windows only and has an override.
- The app's delete never uses a floor above the current version, and a test pins
  `THREAT_REGRADE_FROM_VERSION <= THREAT_RULES_VERSION`.

Known and accepted:

- **Between the deploy and the regrade** the pool reads empty, so a trainer's visit makes the app
  refill their band on prod's CPU, as after every bump until now. The regrade takes minutes, the
  rebuild took more than an hour. Nothing forces the operator to run it: the step is in
  `docs/dev-tooling.md`, in the comment on `THREAT_RULES_VERSION`, and since 2026-12-20 a step of
  the `/deploy` skill for a release that changes the version (owner's call; deliberately not in
  `bin/deploy.sh`, which ships code and needs neither an engine nor the tunnel).
- **The scripts check git, not the running server.** A regrade or a fill started before
  `bin/deploy.sh` has finished writes windows the old app deletes. Same exposure as the fill had.
- A window a session holds whose key differs stays stale and is graded again at every run. With
  stored evidence that costs CPU only; without, its searches.
- A game deleted in the same millisecond as its window's rejection is written can deadlock; one
  of the two transactions is rolled back, and the regrade names the window and goes on.

## Related

- SEED-261220-d5g: the rule candidates whose rounds this makes cheap.
- Phase 282 D-11, D-12: the rules version on stored keys and the lazy delete this changes.
