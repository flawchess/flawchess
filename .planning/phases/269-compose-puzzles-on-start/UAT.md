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

## Status 2026-12-02 (release day)

- Deployed in #534, deploy finished 2026-12-02 09:09 UTC. The owner confirmed the Start flow works on prod.
- Early `entered_at` check: 11 `drill_sessions` rows with `session_date >= '2026-12-02'`, 3 with
  `entered_at` NULL (ids 3365, 3368, 3369, started 07:12 / 08:40 / 09:05 UTC). All three predate the
  deploy, so the old code composed them on page load. The one post-deploy row (id 3370, 09:18 UTC) has
  `entered_at` 2 ms after `started_at`. Re-run with `started_at >= '2026-12-02 09:09:20+00'` at the span read.
- AC-9 (latency) stays open until a few days of `train.compose` spans exist.
