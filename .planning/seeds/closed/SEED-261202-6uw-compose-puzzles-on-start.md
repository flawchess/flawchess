---
id: SEED-261202-6uw
status: promoted
planted: 2026-12-02
planted_during: explore session, no active phase
trigger_when: owner picks it up; no dependency on other work
scope: one phase. Backend: read-only GET /train/sessions/current, entered_at stamp in POST, waiting-count change, Sentry span on composition. Frontend: split useTrainSession into a mount read and a Start/Resume POST. Tests on both sides.
---

# SEED-261202-6uw: Compose the puzzles session on Start, not on page load

Promoted 2026-12-02 to Phase 269 (`.planning/phases/269-compose-puzzles-on-start/`).

Blunder check composes its session when the user presses Start. Puzzles compose (and write) a full session on every Today mount, because `POST /train/sessions` doubles as the landing's status read. Composing on Start stops sessions being created for visitors who never train, stops foreign blunders being burned unseen, lets games imported later in the day reach today's session, and removes machinery that exists only because of the mount compose.

## Why This Matters

- Prod, last 14 days (2026-12-02, prod DB): 81 of 456 puzzle sessions (18%) were composed and never entered; 41 of those expired untouched. They froze 310 SR slots, 87 herrings and 14 foreign blunders.
- Foreign blunders count as served forever, solved or not (`_served_foreign_positions`, D-17 of Phase 263), so those 14 are lost to the user.
- The session is frozen at the first visit of the day, so a game imported and analyzed later that day cannot enter today's session.
- Machinery that exists because of the mount compose: `_discard_if_untouched_and_resized` plus the frontend re-read after a settings save (`requestSessionReread`), the badge's "doomed session" branch in `get_waiting_puzzle_count`, and the separate `POST /sessions/{id}/enter` stamp that tells visitors from starters.

## What Was Established

All 2026-12-02, from code and the prod DB.

- `POST /train/sessions` (`app/routers/train.py:125`) calls `compose_and_materialize_session` (`app/repositories/train_repository.py:3549`). `useTrainLoop` fires it on the first Today visit as a status read; Start/Resume only flips local loop state and calls `/enter` (`app/routers/train.py:297`).
- The nav badge is `pending_count` from `GET /train/progress` (`App.tsx:212`), i.e. `modes.puzzles.pending + modes.blunder_check.pending`. The puzzles part is `get_waiting_puzzle_count` (`train_repository.py:1855`), which is read-only and never composes. With no open session it estimates `min(n, due SR + untracked pool + herrings)`. The badge therefore does not depend on the mount compose; the no-open-session estimate is already what every user sees before their first visit of the day.
- That estimate leaves out foreign blunders, but composition fills any shortfall with them: 0 of 456 sessions were short (`puzzle_count < requested_count`), and 41 contained foreign blunders. Users with thin own material are undercounted on the badge today.
- The cross-mode cooldown is not affected by eager composition: `puzzle_cooled_pairs` (blunder check side) counts only solved SR rows, and `blunder_check_cooled_pairs` only started windows.
- `_resume_session` is not a pure read: its lazy-completion path (Phase 263) can complete a finished-but-open session and credit the day.
- `_pool_state` (`train_repository.py:2069`) derives `exhausted` from `waiting_count == 0`.
- Sentry had no spans for the endpoint, so composition latency is unmeasured.

## The Idea

Shape A (owner's choice, 2026-12-02):

- New read-only `GET /train/sessions/current` for the landing: returns the open or completed-in-window session if one exists (puzzles with answer keys, solved results, score), never composes.
- `POST /train/sessions` runs only on Start/Resume: resumes an open session or composes a new one.
- The badge estimate with no open session becomes the full session size.

Alternatives set aside:

- **B**: drop the session read on mount and drive the landing from `/progress` alone, adding the resume total and `points_today` to the puzzles mode. One endpoint fewer, but more frontend rework, and the landing loses the server's resume/completed session it already renders correctly.
- **C**: fix only the badge undercount and keep the mount compose. Leaves the burned foreign blunders, the frozen daily set and the resize machinery.

## Settled Decisions

Owner's answers, 2026-12-02:

- A short wait on pressing Start is acceptable.
- Badge: with no open session, the puzzles pending count is the full `puzzles_per_session` (on a scheduled day, unchanged `badge_visible` rule), accepting a rare overcount over a more complicated estimate.
- **D1**: Start and Resume both call `POST /train/sessions`, which stamps `entered_at` (if null) itself. The `/enter` endpoint and its frontend call are removed. One entry path; `entered_at` keeps its meaning for the activity dashboard.
- **D2**: the `GET` treats an untouched open session whose size no longer matches `puzzles_per_session` as absent (the same `_is_untouched_and_resized` predicate the badge uses). The discard itself stays in `POST`. The frontend drops `requestSessionReread` after a settings save and invalidates the `GET` query instead.
- **D3**: Start shows a spinner while composing; no prefetch. Add a Sentry span around composition, ship regardless, and open a follow-up only if prod p95 exceeds 2 s.

Defaults settled by Claude (owner may override):

- The `GET` never composes, never expires a session and never discards one; an expired open session reads as absent. It reuses the resume path including its lazy completion, which is idempotent.
- The fresh landing count with no session comes from `modes.puzzles.remaining` in `/progress` (now the full session size).
- The empty-state screens (`no_material`, `exhausted`, generic) stay but are reached only when Start composes an empty session, effectively unreachable while foreign blunders fill short sessions. With the new count, `exhausted` no longer triggers from `/progress`; not redesigned in this phase.
- Sessions composed before the deploy and never entered are resumed and stamped by the first Start. No migration.
- Blunder check's flow is unchanged.

## Acceptance Criteria (draft for CONTEXT.md)

1. Visiting Today with no session writes no `drill_sessions` / `drill_solves` / `drill_items` rows (backend test on the `GET`, plus a browser UAT check of the dev DB).
2. Pressing Start composes, stamps `entered_at`, and enters the loop; Resume resumes an open session (tests + browser UAT).
3. The badge shows the full session size before Start on a scheduled day, the exact remainder after Start, and 0 once done (repository tests on `get_waiting_puzzle_count` / `get_progress`).
4. Changing the session size before solving anything updates the landing count without a reload, and the next Start composes the new size (frontend test + UAT).
5. Completed and resume landings render as today (frontend tests).
6. A Sentry span wraps composition (named check in prod after deploy).

## Related

- `app/repositories/train_repository.py`: `compose_and_materialize_session`, `_resolve_existing_session`, `_resume_session`, `get_waiting_puzzle_count`, `_pool_state`, `stamp_session_entered`
- `frontend/src/hooks/useTrainSession.ts`, `frontend/src/hooks/useTrainLoop.ts`, `frontend/src/components/train/TrainStartScreen.tsx`, `frontend/src/components/train/puzzlesLanding.ts`
- Blunder check's compose-on-start flow: `app/routers/blunder_check.py`
- Phase 263 (foreign blunders replace lichess fillers): `.planning/seeds/closed/SEED-261120-jnw-foreign-blunders-replace-lichess-fillers.md`
