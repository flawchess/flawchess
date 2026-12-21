---
id: SEED-261221-k4r
status: planted
planted: 2026-12-21
planted_during: Phase 285 (Threat Check question exclusions), the regrade on dev
trigger_when: A rule round where the second regrade run is forgotten or is a nuisance; or the next change to the regrade
scope: Small. The regrade service and the operator script; no rule change, nothing a trainer sees
---

# SEED-261221-k4r: the regrade and sequences held by prepared sessions

After a rule round the regrade keeps a sequence that a session holds and whose key differs, or
(since Phase 285) that holds a question that is no longer asked. For a started session that is
right: it is history. A prepared session that was never started is not history. The app drops it
at the trainer's next visit (`drop_stale_prepared_session`) and serves nothing of it, and its kept
sequences then wait for a regrade again. Until the operator runs the regrade a second time,
`fill_pool.py --execute` refuses ("regrade_windows.py first").

Measured 2026-12-21: prod holds 160 sequences of rules version 7 in prepared sessions only, about
35 of them with an excluded question. On dev the case showed within minutes of the regrade (one
pool sequence).

Idea: the regrade treats a sequence that only prepared sessions hold as unserved. It would take
the sequence out of those sessions (or drop the sessions, as the app does anyway) and regrade or
delete it in the same run. Open: whether an operator script may delete prepared sessions, and the
race with a trainer who starts one at that moment (the trainer lock of `repo.lock_trainer`).

Today's workaround is documented in `docs/dev-tooling.md` and the deploy skill: run the regrade
again when the fill asks for it.
