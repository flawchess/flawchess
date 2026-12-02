# Phase 269: Compose the puzzles session on Start, not on page load (SEED-261202-6uw)

Promoted 2026-12-02 from `.planning/seeds/SEED-261202-6uw-compose-puzzles-on-start.md`.
The seed holds the motivation, the prod numbers and the rejected shapes (B, C); this file holds
what is locked and how the phase is judged.

## Goal

Visiting Train Today never composes or writes a puzzles session. The landing reads an existing
session (open, or completed in its window) through a read-only `GET /train/sessions/current`.
Start and Resume call `POST /train/sessions`, which resumes or composes and stamps `entered_at`.
The nav badge stays correct throughout: full session size before Start, the exact remainder
after, 0 once done.

## Locked decisions

Owner, 2026-12-02 (explore session):

- **D-01** Shape A: a new read-only `GET /train/sessions/current` for the landing; composition
  runs only in `POST /train/sessions` on Start/Resume.
- **D-02** A short wait on pressing Start is acceptable.
- **D-03** Badge: with no open session, the puzzles pending count is the full
  `puzzles_per_session` (on a scheduled day, unchanged `badge_visible` rule). A rare overcount is
  accepted. Reason: composition always fills a short session with foreign blunders (0 of 456
  prod sessions short in 14 days), so the old own-material estimate undercounted.
- **D-04** Start and Resume both call `POST /train/sessions`, which stamps `entered_at` when it is
  null. `POST /train/sessions/{id}/enter` and the frontend `markSessionEntered` call are removed.
- **D-05** The `GET` treats an untouched open session whose size no longer matches
  `puzzles_per_session` as absent (the `_is_untouched_and_resized` predicate the badge already
  uses). The discard stays in `POST` (`_discard_if_untouched_and_resized`). The frontend drops
  `requestSessionReread` after a settings save and invalidates the `GET` query instead.
- **D-06** Start shows a spinner while composing; no prefetch. A Sentry span wraps composition;
  ship regardless and open a follow-up only if prod p95 exceeds 2 s.

Claude's defaults (owner may override):

- The `GET` never composes, never runs `expire_stale_sessions`, never discards. An expired open
  session reads as absent. It reuses `_resume_session` including its lazy completion (Phase 263),
  which is idempotent and keeps day credit correct.
- With no session, the landing's fresh count is `modes.puzzles.remaining` from `/progress`.
- Empty-state screens (`no_material`, `exhausted`, generic) stay as they are, reached only when a
  Start composes an empty session. With D-03, `_pool_state` no longer returns `exhausted` from
  `/progress` in practice; not redesigned here.
- Sessions composed before the deploy and never entered are resumed and stamped by the first
  Start. No migration.
- Blunder check's flow is unchanged.

## Deferred

- Prefetching or speeding up composition (only if the D-06 span shows p95 > 2 s).
- Redesigning the puzzles empty states now that composition effectively never comes up empty.

## Acceptance criteria

| AC | Outcome | Evidence |
|----|---------|----------|
| AC-1 | `GET /train/sessions/current` with no session returns no session and writes no `drill_sessions` / `drill_solves` / `drill_items` rows | backend test; browser UAT: visit Today, check the dev DB |
| AC-2 | `GET` returns an open session (remaining puzzles, solved results) and a completed-in-window session as `POST` does today | backend tests |
| AC-3 | `GET` treats an expired open session and an untouched resized session as absent, without writing | backend tests |
| AC-4 | `POST` on Start composes and stamps `entered_at`; on an open session it resumes and stamps a null `entered_at` once | backend tests |
| AC-5 | `/enter` endpoint and the frontend call are gone | grep + `npm run knip` in the gate |
| AC-6 | Badge: full session size before Start on a scheduled day, exact remainder after Start, 0 once done, 0 with puzzles off | repository tests on `get_waiting_puzzle_count` / `get_progress` |
| AC-7 | Landing: fresh (count from `/progress`), resume ("N of M done") and completed (score) render as today; Start shows a spinner while composing | frontend tests; browser UAT |
| AC-8 | Changing the session size before solving updates the landing count without a reload, and the next Start composes the new size | frontend test; browser UAT |
| AC-9 | A Sentry span wraps composition | test or code check now; named prod check after deploy (UAT.md) |
