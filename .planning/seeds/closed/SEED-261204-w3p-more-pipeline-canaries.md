---
id: SEED-261204-w3p
status: promoted
promoted_to: Phase 272
promoted: 2026-12-04
planted: 2026-12-04
planted_during: explore session, no active phase for it (Phase 271 open; its canary b had just caught a duplicate-analysis overwrite)
trigger_when: After Phase 271's week-later canary reading (AC-9, due about 2026-12-10), so the threshold reset there and the new canaries land in one change to the same file. Earlier if another pipeline defect is found by hand
scope: One small phase. SQL, `bin/health_check.sh`, the morning health-check prompt, one line in the close-phase checklist. No app code, no migration, no engine or Maia work. Thresholds stay provisional until about two weeks of readings exist
---

# SEED-261204-w3p: More data canaries for the import and analysis pipeline

Promoted 2026-12-04 to Phase 272 (`.planning/phases/272-pipeline-canaries/`). Decisions are numbered anew
there (D-01 to D-14).

Closed 2026-12-04: Phase 272 is merged (`.planning/phases/272-pipeline-canaries/SUMMARY.md`). Open question 1
(the thresholds) is its AC-12 leg; question 3 was answered against the 7-day lichess-eval window (too slow).

The three canaries of Phase 271 guard one bug class (the lease skips). The other costly class (short stored
lines, Phase 252) has no daily check, the import side has only liveness checks, and nothing is aimed at a
defect nobody has predicted yet. This seed adds cheap, read-only SQL canaries for the known classes and a
small set of mechanical checks for unknown ones.

## Why This Matters

- Repairs are expensive because defects run unnoticed. The lease skip ran from 2026-07-03 to 2026-12-02 and
  cost Phase 271's repair (about 1.65M re-searches on prod). The short lines needed about three weeks of
  repair runs (2026-11-12 to 2026-12-02, `reports/line-repair/`).
- A canary bounds the damage to about a day. Canary b proved it: it flagged the duplicate-analysis overwrite
  on 2026-12-04, one day after the lease fix went live (fix in `eval_apply.DUPLICATE_SUBMIT`).
- Owner's view (2026-12-04): canaries are an effective and cheap way to improve data integrity; add more.

## What Was Established (2026-12-04, read-only prod MCP queries and code read)

### Coverage today

- Daily, `bin/health_check.sh` (read by the unattended morning check, `bin/morning_health_check.prompt.md`):
  canary a (non-last rows without a best move), b (empty flaw lines whose node-0 row has no pv), c (flaw rate
  at the middlegame entry against the plies before and after). Population: engine games completed in the last
  24 hours, guests and lichess-eval games excluded. WARN only. The three take 2.3 s on prod.
- On demand only, `/db-report` Section 3: Check A (count columns on `games` vs `game_flaws`), B (eval coverage
  vs count columns), C (opening cache vs lichess median), D (opening bounce rate).
- In the test suite: the ground-truth pipeline test (Phase 271 D-17).
- Import side: stuck jobs, failed jobs, backlog per lane. Nothing reads the content of imported games.

### Past defects against coverage, with today's prod reading (last 24 h, 3,185 to 3,205 engine games)

| Bug class | Repair | Daily canary | Reading |
|---|---|---|---|
| Lease skips | Phase 271 | a, b, c | clean |
| Short stored lines | Phase 252 | none | 716 of 37,987 lines have 2 plies or fewer; 648 are mate lines (row k-1 has `eval_mate`), 12 sit at the game end, 56 are unexplained (0.15%; 27% before the fix) |
| Opening cache poisoned | Phase 220 | on demand (Check C) | not run |
| Count columns vs `game_flaws` | none yet | on demand (Check A) | 0 mismatches in 3,205 games |
| Eval missing on a searchable row | none yet | none | 0; all 1,117 missing evals are on row `ply_count - 1` (the final position: checkmate, or 52 drawn end positions) |
| Import drops or half-parsed games | none yet | none | 0 of 41,931 games in 7 days; 82 have a NULL `ply_count`, all with no moves in the PGN |

### Why day-over-day chess statistics do not work as canaries

Only 7 to 21 users contribute analysed games per day. Over the 35 days to 2026-12-04 blunders per 100 plies
ranged from 4.61 to 10.27 per day, mean ACPL from 44.6 to 93.4. The lease skip moved flaws per game by
roughly 1 to 2% (estimate: about 10% of games lost one of about 7 flaws). A band wide enough for the user mix
cannot see a defect of that size.

### What is stable regardless of who played (measured on the same 24 h window)

- Fill rates of pipeline-written columns. The lease skip would have shown on its first day: non-last rows
  without a best move from about 0.1% to 2.09%, empty flaw lines from 0 to above 10%.
- Mirror quantities inside the same games:
  - mean `eval_cp` on even rows (after White's move) +7, on odd rows (after Black's move) +57, first four plies
    +33. The mover loses about 25cp per move; a shifted or sign-flipped eval swaps or flattens the gap;
  - flaws by White 11,379, by Black 11,644 (49.4% / 50.6%); by the user 11,175 of 23,023 (48.5%);
  - the eval on row `ply_count - 2` agrees in sign with the result in 1,212 of 1,316 resignations (92%); a
    mate eval there has the winner's sign in 1,090 of 1,090 checkmates.

### Readings that look like defects and are not (exceptions a canary must carve out)

- A pv without a best move: 266 rows in 264 games. It is the final-position row when the last move of the game
  was a flaw: the refutation line is stored there, a best move never is. Non-last rows are clean.
- Count columns NULL on a completed game: 20 games, all chess.com games without moves (`ply_count` NULL).
- Maia columns NULL on flaws in a game stamped `maia_flaws_completed_at`: 165 flaws, all in games without a
  rating (lichess anonymous or AI opponents, FlawChess bot games).
- Lichess imports without clocks: 29 of 85 in 24 h; without a rating: 26 of 85. Not investigated; lichess
  volume is too low for a daily share.
- The stored line does not start with the stored best move: 446 of 37,987 (1.2%), 365 of them at ply <= 20.
  Probably the best move comes from the opening cache and the line from the game's own search (not
  confirmed). Not usable as a zero-tolerance invariant.

### Cost notes from the probes

- Queries keyed on `full_evals_completed_at` over the 24 h window (about 170k `game_positions` rows, 23k
  flaws) returned promptly, including the window-function ones.
- One probe keyed on `blobs_completed_at` ran over two minutes and was cancelled. Probably the repair feed and
  tier 4 stamp far more games per day than the completion window holds (not verified).
- Import-side probes on `games.imported_at` (24 h and 7 days, with a regex on `pgn`) returned promptly.

## The Idea

Two groups of read-only SQL canaries in the daily health check, same style as today's three.

**Regression guards for known classes**

1. Short lines: share of stored lines with 2 plies or fewer, excluding mate lines and game-end rows.
2. Missing evals on searchable rows (rows before `ply_count - 1`), folded into canary a's scan.
3. Count columns on `games` against `game_flaws` rows (the daily, cheap form of Check A), and count columns
   NULL on a game that has moves (Check B).
4. Opening cache: rows written or confirmed in the last 24 h, by the cache's own `disagreements` and
   `confirmed` columns (`opening_position_eval.written_at`, `confirmed_at`).
5. Import field completeness per platform over games imported in the window: games without positions that
   have moves in the PGN, ply-count mismatch, gaps in the ply sequence, no clocks, NULL time-control bucket,
   NULL rating, NULL ECO.

**Checks for classes nobody predicted**

6. Fill-rate profile: one block that prints, per pipeline-written column, the share of empty values on
   yesterday's rows (`eval`, `best_move`, `pv` at flaw plies, both line blobs NULL and `[]`, tactic tags given
   a non-empty line, Maia columns given ratings, `tempo`, `phase`, clocks).
7. Mirror checks: even-row against odd-row mean eval, White against Black flaw share, final eval against the
   result.

Alternatives set aside:

- Day-over-day bands on chess rates (flaws per game, ACPL, accuracy): too noisy, see above.
- A nightly re-search of a sample of games against a fresh engine (Phase 271 D-19 as a recurring job): the
  only shape that catches evals that are plausibly but slightly wrong. Set aside by the owner: no Stockfish or
  Maia for canaries.
- "Line starts with the stored best move": 1.2% differ today for a benign reason.

## Settled Decisions (2026-12-04)

Owner's answers:

- **Scope includes checks aimed at the next unknown class**, on the condition that they do not load the
  server. No Stockfish or Maia runs for canaries; statistical checks only.
- **The benchmark DB is out of scope.**
- **D1 Mechanical checks, no day-over-day chess statistics** (fill rates, mirror checks, consistency). Reason:
  the user-mix noise measured above.
- **D2 Fixed thresholds as named constants, set from about two weeks of readings.** Every line prints its value
  and its denominator daily. No stored history and no automatic baseline. Reason: the health check stays
  stateless and read-only.
- **D3 A process rule: a phase that adds a pipeline-written column or table adds its canary line** (fill rate,
  expected value stated). One line in the close-phase checklist. Reason: a column broken from birth has no
  healthy baseline; the short lines were short from the first day, so there was never a step to detect.
- **D4 Import checks are field completeness per platform, with a minimum-games floor.** Finding games the
  platform has and we never fetched needs API calls and stays out.
- **D5 Opening cache: the cache's own `disagreements` counters on rows written in the last 24 h.** The
  comparison against lichess medians (Check C) stays on demand in `/db-report`.

Defaults set by Claude (the owner accepted the list as a whole; each can be overridden):

- WARN only, never FAIL; counts with denominators; attempt-cap games on their own line (as Phase 271 D-18).
- Population as today: engine games completed in the last 24 h, guests excluded. Lichess-eval games (about 6
  a day on prod) get a 7-day window; so does any share whose daily denominator is below its floor.
- Windows key on `full_evals_completed_at` and `imported_at`, never on `blobs_completed_at`.
- The canary SQL moves out of `bin/health_check.sh` into its own file, run by the same read-only psql call.
- Each canary gets a seeded-bad-row check on the dev DB (as Phase 271 AC-19), and its prod runtime is
  recorded. The whole section stays under about 10 s; a query that does not fit is sampled or dropped.
- The morning prompt gets one reading rule per new WARN: what it means and what to query next.

## Open Questions

1. The thresholds. Answered by about two weeks of daily readings after the lines exist; until then they are
   provisional, as in Phase 271.
2. The cost of the opening-cache query (4.9M rows, no reading yet). Answered by one EXPLAIN ANALYZE on prod.
3. Whether tactic-tag and blob fill rates fit the budget when read through the completion window (the
   `blobs_completed_at` probe did not finish). Answered by timing the query in canary b's form.
4. Whether the lichess no-clock and no-rating shares (29 and 26 of 85) are normal. Answered by a look at
   those games before the floor and the threshold are set.

## Constraints

- Prod has `max_connections=50`; the canaries run on the one psql session of the health check.
- `games` has no index on `full_evals_completed_at`; every canary seq-scans it (about 1.3 s). Share one
  materialised set of the day's games across checks where psql allows it.
- The health check is read-only by design and must stay so.

## Related

- Phase 271 (`.planning/phases/271-lease-skip-fix-and-repair/`), D-17 and D-18, AC-9 and AC-19.
- SEED-261202-k8r (lease skips), SEED-261112-s4v (short lines, Phase 252), SEED-164 (opening cache, Phase 220).
- SEED-261202-e4n (strict entry eval readers): its single accessor changes the convention the even/odd mirror
  check relies on.
- SEED-261112-f7q (label reproducibility): the reason labels are not compared across two analyses here.
- `bin/health_check.sh`, `bin/morning_health_check.prompt.md`, `.claude/skills/db-report/SKILL.md` Section 3.
