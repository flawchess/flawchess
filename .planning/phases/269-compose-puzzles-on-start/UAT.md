# Phase 269 UAT: legs open after merge

## AC-9: compose latency in prod (after the release that ships Phase 269)

A few days after the deploy, read the `train.compose` span in Sentry (org `flawchess`, region
de.sentry.io): `span.op:train.compose`, p50 / p95 / max over at least 3 days. Compare with the
pre-change baseline in `SUMMARY.md` (p50 147 ms, p95 1.2 s for the whole endpoint, mostly resumes).

- p95 <= 2 s: close AC-9.
- p95 > 2 s: open a follow-up seed for speeding up composition (D-06).

Also check that `drill_sessions` rows composed after the release all carry `entered_at`
(`select count(*) filter (where entered_at is null) from drill_sessions where session_date >= <release date>`
on prod should be 0).
