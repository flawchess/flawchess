# Phase 269 SUMMARY: Compose the puzzles session on Start, not on page load

Branch `phase/269-compose-puzzles-on-start` (worktree `../flawchess-269`), 2026-12-02.
Seed: `seeds/closed/SEED-261202-6uw-compose-puzzles-on-start.md`.

## What shipped

- **Landing read.** `GET /train/sessions/current` returns `{today, session}`: today's open session
  or the completed session still in its window, null when there is none yet. It never composes,
  never runs `expire_stale_sessions` and never discards; an expired open session and an untouched
  session whose size no longer matches `puzzles_per_session` read as absent (D-05). The only write
  is the resume path's idempotent lazy completion. Repository: `read_current_session`, sharing
  `_resolve_existing_session` with the compose through a `read_only` flag.
- **Start composes.** `POST /train/sessions` runs only on Start/Resume and stamps `entered_at` on an
  open session it resumes or a session it composes (first write wins), never on a completed one.
  `POST /train/sessions/{id}/enter` and the frontend `markSessionEntered` are gone (D-04).
- **Badge.** `get_waiting_puzzle_count` with no open session returns `puzzles_per_session` instead
  of the own-material estimate (D-03). Open session: unsolved remainder; done: 0; off: 0.
- **Sentry span** `train.compose` around composition in the POST (D-06).
- **Frontend.** `useTrainSession` splits `loadSession()` (the read) from `composeSession()` (Start).
  The landing has a `none` state (no session yet, count from `/train/progress`), keys the daily host
  persona on the read's `today`, shows a spinner on Start while composing and
  "Couldn't start. Please try again." on the puzzles row when the compose fails.

## Acceptance criteria

| AC | Status | Evidence |
|----|--------|----------|
| AC-1 | pass | `test_current_session_without_session_is_null_and_composes_nothing`, `test_read_current_session_without_settings_writes_nothing`; browser UAT: a fresh guest (dev user 169) visited Today, `select count(*) from drill_sessions where user_id=169` = 0 |
| AC-2 | pass | `test_current_session_returns_open_session_without_stamping`, `test_current_session_returns_completed_session_in_window`; UAT: reload after Start showed the open session (badge 2) |
| AC-3 | pass | `test_read_current_session_expired_open_session_is_absent_and_not_flipped`, `test_current_session_treats_untouched_resized_session_as_absent` |
| AC-4 | pass | `test_post_session_stamps_entered_at_once_on_resume`, `test_post_session_never_stamps_a_completed_session`; UAT: Start composed session 379 with `entered_at` 07:28:53 |
| AC-5 | pass | `test_enter_endpoint_is_gone`; `npm run knip` clean with `markSessionEntered` removed |
| AC-6 | pass | waiting-count tests in `tests/repositories/test_train_repository.py` (`test_waiting_count_no_session_is_full_session_size`, `..._open_unexpired_session_subtracts_solved`, `..._completed_session_in_window_returns_zero`, `test_puzzles_off_waiting_count_zero`), `test_progress_returns_200_with_every_field` |
| AC-7 | pass | `Train.solveLoop.test.tsx` "no session yet: ... composes with a spinner and then enters the loop"; resume and completed landing tests green; `TrainStartScreen.test.tsx` "no session yet (Phase 269)"; UAT: spinner on Start, then the solve screen |
| AC-8 | pass | `TrainStartScreen.test.tsx` "a re-read with no session keeps the landing mounted"; UAT: size 6 -> 3 before solving updated the badge 2 -> 3 without a reload, the read left session 379 in place, Start discarded it and composed 380 (3 puzzles, requested 3) |
| AC-9 | code done, prod check open | span in `app/routers/train.py`; the prod reading is a post-deploy leg in `UAT.md` |

Gates: see "Pre-merge gate" below.

## Review

`/code-review` (default level) on the phase diff: 3 important, 5 nits, all addressed in a8888ac73.
Each bug fix has a test that fails with the fix reverted (checked one by one, then restored):

- Settings save with no session blanked the landing to Loading mid-edit -> `TrainStartScreen`
  loads only before the first read (`today === null`).
- Blunder-check Start during a puzzles compose mounted both views -> its Start is disabled while
  composing, `handleStartBlunderCheck` returns early, and `enterLoop` asks `shouldEnter` when the
  compose lands.
- A read landing after Start replaced the composed session with null -> compose epoch in
  `useTrainSession`, and `useTrainLoop` skips the stale re-read while starting or in the loop.
- Nits: route step recorded only on a real loop entry (`onEntered`); Start error clears on the next
  read; `entered_at` never stamped on a completed session; comments in `activity_queries.py`,
  `types/train.ts` and `puzzlesLanding.ts` updated; D-05 deviation recorded below.

## Deviations from CONTEXT.md

- **GET response shape (D-01).** `{today, session}` instead of a bare nullable session: the daily
  host persona is keyed on the session date, and without a session before Start it fell back to
  Tank every day.
- **D-05 mechanism.** The frontend keeps `requestSessionReread` (now a read, never a compose) instead
  of a TanStack query invalidation. The read stays a mutation-driven call so the StrictMode recovery
  in `useTrainLoop` still holds, and the review's race findings were fixed on this path (epoch guard,
  gated re-read) rather than by a rewrite to `useQuery`.

## Learned

- Prod baseline before the change (Sentry, `/api/train/sessions`, 14 days to 2026-12-02, mostly
  mount reads that resumed): p50 147 ms, p95 1.2 s, max 4.8 s over 1420 calls. Composes are the
  tail, so Start will likely wait 1 to 2 s.
- Dev showed the D-03 overcount: a fresh guest's badge said 6 and Start composed 2 (thin dev foreign
  pool at that level). Prod had 0 short sessions in 14 days.
- A worktree backend can't find the main checkout's `.env` through `load_dotenv()` (it searches from
  the code's own directory); UAT ran with cwd at the main checkout and placeholder LLM keys.

## Behaviour change for the owner

- The "no own puzzles today" sentence needs the session's `own_puzzle_count`, so it shows only once a
  session exists (after Start, on Resume), not on the pre-Start landing. The score screen's line is
  unaffected.

## Deferred

- Prefetching or speeding up composition, only if the prod span shows p95 > 2 s (D-06).
- Redesigning the puzzles empty states: with D-03, `/progress` no longer reports `exhausted` before a
  session exists, and an empty compose is effectively unreachable while foreign blunders fill sessions.
