# Phase 272 plan: pipeline canaries

Written 2026-12-04 after the measurements below. One plan, executed inline in the worktree
`../flawchess-272` on `phase/272-pipeline-canaries`.

The two reviews changed parts of sections 2 to 4 (the last-rows stratum of d, the waiting
lines, canary h's conditions and its 5% field threshold, the cache floors): `SUMMARY.md` is
the record of what shipped.

## 1. What was settled before code (prod, 2026-12-04, read-only MCP, 24 h window)

| Question from CONTEXT | Answer |
|---|---|
| Has Phase 271's week-later reading reset the thresholds of a, b, c? | No, it is due about 2026-12-10. The constants stay where they are (top of `bin/health_check.sh`), so that reset edits the same lines as planned and nothing has to be carried over. Only the SQL moves. |
| Is `CREATE TEMP TABLE` refused under `default_transaction_read_only=on`? | Yes, on Postgres 18.6: `cannot execute CREATE TABLE AS in a read-only transaction` (also `SELECT INTO`). Checks that share a scan are rows of one statement. |
| Cost of canary g on `opening_position_eval` | 0.72 s cold (parallel seq scan, 5.5M rows, no index on `written_at` or `confirmed_at`). 27,556 rows touched in 24 h: 65 with a disagreement (0.24%), 1 with two. |
| Do the tag and blob fill rates fit the budget? | Yes for the 24 h window: 1.6 s for flaws, blobs, tags, Maia columns and three position rows per flaw. No over a 7-day lichess-eval window: 15.9 s on a cold cache, 3.8 s warm. |
| Are the lichess no-clock and no-rating shares normal? | Yes. All 29 no-clock games have an unlimited (`time_control_str` NULL) or correspondence (`1/86400`) time control and no `%clk` in the PGN. All 26 no-rating games are computer games. With the conditions "live time control" and "human opponent" both checks read 0 on every platform. |
| Can pytest run the canary file? | Yes. The file uses only `\echo` and shell-style `${CANARY_...}` placeholders, so a small loader splits it into statements and runs them on the test session after `SET TRANSACTION READ ONLY`. AC-3 to AC-9 become tests; the read-only setting makes any writing statement fail the test (claim 1). |

Other readings that shape the design:

- The cost of every canary is the seq scan of `games` (2.7 GB heap): 0.9 s warm and parallel,
  about 4 s on the first cold read. The position and flaw work on top is 0.1 to 0.7 s. An index
  on `full_evals_completed_at` and `imported_at` would cut the section to about 2 s, but a
  migration is out of scope here.
- Lichess-eval volume is not "about 6 a day": over the last week it was 1 to 1,839 games a day
  (3,890 in 7 days, from 4 to 5 users).
- Engine volume was 641 to 9,294 games a day over the last week (3,234 today).
- All completion stamps (blobs, Maia, the four facepalm passes, best moves) are set on every
  engine game completed in the window. NULL blobs exist only on games completed a minute ago,
  so each fill rate is read under its own stamp.
- 647 of the 648 short mate lines are mate-in-1 positions, where a line cannot be longer than
  2 plies.
- Count columns equal the flaw rows per colour in 3,214 of 3,214 engine games.

## 2. Where I read CONTEXT differently (overrule any of these)

1. **Lichess-eval games are read over 24 h, not 7 days (D-10).** The 7-day read costs 15.9 s
   cold, and its premise (6 games a day) was one day's reading. They are a second population in
   the flaw statement, with the same floors, so a quiet day prints numbers without a verdict.
   `CANARY_LICHESS_WINDOW_HOURS` is its own constant and can be widened later.
2. **Canary e is not folded into canary a's statement.** a, b and c move byte-identical (D-12,
   claim 4, and the 271 reset still to come). e shares a new position scan with j.1 and j.3.
3. **The mate carve-out of d is tighter than "row k-1 has `eval_mate`":** only mate-in-1
   positions are excused. A short line from a longer mate counts as short. Both carve-outs
   (mate-in-1, last three rows) are printed as their own "not judged" lines.
4. **d counts flaw lines (two per flaw), as canary b does,** not distinct `pv` rows. It reads
   them through the flaws with index lookups instead of scanning every position row.
5. **Canary h includes guest games** (close to half of the imports, same import code; the
   seed's reading of 5,585 chess.com games included them). Its structural checks (no positions,
   ply count, ply gaps, phase, SAN) warn at any volume; the floor applies to the four shares.
6. **Lines beyond the list in CONTEXT**, all free in the same scans: an eval on the
   final-position row and a row with both cp and mate (two states a correct write cannot
   produce, both 0 today); accuracy or ACPL missing on a game with moves; the opening cache's
   own empty-value and short-line shares.

## 3. Design

- **`bin/health_canaries.sql`**, new. Blocks of one `\echo [label]` line and one `SELECT`.
  Order: a, b, c (unchanged), then
  - positions of the day's engine games: e, two i lines, j.1, j.3;
  - flaws of the day's engine and lichess-eval games: d, f, the flaw and game lines of i, j.2;
  - opening cache: g, cache lines of i and d;
  - imports per platform: h with the import-written lines of i.
- **Output.** The long blocks print `games | check | n | of | value | verdict`, one line per
  check. Verdicts: `ok`, `WARN`, `low n` (below its floor), `info` (never judged: a printed
  exclusion, or an attempt-cap line), `no games`. The engine line always prints, so an empty
  window reads as `no games`, not as silence. Canary h prints one line per platform with
  `count/denominator` cells, a verdict and the list of fields that warned.
- **`bin/health_check.sh`.** The inline canary SQL is replaced by the file, spliced into the
  same psql heredoc on the server (the remote script is assembled from two heredocs and the
  file). Every `CANARY_*` constant is passed to the server by a loop, so a new constant cannot
  be forgotten. New constants at the top, each marked provisional. `\timing on` before the
  canaries prints each block's runtime every day.
- **`tests/test_health_canaries.py`.** Loader plus seeded-row tests inside the rolled-back
  `db_session`: one test per AC-3 to AC-9, the benign cases of AC-10, claim 3 (empty window),
  claim 1 (read-only), and a test that the placeholders in the file and the constants in the
  script are the same set. Floors are lowered in the tests; thresholds are the script's.
- **`bin/morning_health_check.prompt.md`**: one reading rule per new WARN (AC-13).
- **`.claude/skills/close-phase/SKILL.md`**: the D-06 rule (AC-14).
- **`CHANGELOG.md`** operations bullet, **`UAT.md`** with the AC-12 leg.

## 4. Provisional thresholds (reset in AC-12)

| Constant | Value | Today's reading |
|---|---|---|
| `CANARY_LICHESS_WINDOW_HOURS` | 24 | |
| `CANARY_SHORT_LINE_MAX_PLIES` / `_WARN_PCT` | 2 / 1 | 0.15% (27% before Phase 252) |
| `CANARY_MISSING_EVAL_WARN_PCT` | 0 | 0 of 163,142 |
| `CANARY_IMPOSSIBLE_ROW_WARN_PCT` | 0 | 0 |
| `CANARY_EVAL_GAP_MIN_CP` | 15 | gap +50 (means +7 and +57) |
| `CANARY_RESIGN_EVAL_AGREE_MIN_PCT` | 80 | 92% |
| `CANARY_MATE_EVAL_AGREE_MIN_PCT` | 99 | 100% |
| `CANARY_COUNT_MISMATCH_WARN_PCT`, `CANARY_NULL_COUNT_WARN_PCT` | 0 | 0 of 3,214 |
| `CANARY_NULL_ACCURACY_WARN_PCT` | 5 | 0.47% |
| `CANARY_MISSING_LINE_WARN_PCT` | 0.5 | 1 of 23,107 |
| `CANARY_NULL_BLOB_WARN_PCT` / `CANARY_EMPTY_BLOB_WARN_PCT` | 0.5 / 1 | 0 / 0.06% |
| `CANARY_MISSED_TAGGED_MIN_PCT` / `CANARY_ALLOWED_TAGGED_MIN_PCT` | 3 / 10 | 7.9% / 20.1% |
| `CANARY_NULL_TEMPO_WARN_PCT` | 5 | 1.46% |
| `CANARY_NULL_MAIA_WARN_PCT` | 1 | 0 |
| `CANARY_NULL_MATERIAL_WARN_PCT` | 2 | 0.15% |
| `CANARY_WHITE_FLAW_SHARE_MIN_PCT` / `_MAX_PCT` | 45 / 55 | 49.4% |
| `CANARY_CACHE_DISAGREE_WARN_PCT` / `_REPEAT_DISAGREE_WARN_PCT` / `_EMPTY_WARN_PCT` | 2 / 0.5 / 0 | 0.24% / 0.004% / 0 |
| `CANARY_IMPORT_STRUCTURE_WARN_COUNT` / `CANARY_IMPORT_FIELD_WARN_PCT` | 0 / 1 | 0 / 0 |
| Floors: `CANARY_MIN_FLAW_ROWS`, `_MIN_GAMES`, `_MIN_EVAL_ROWS`, `_MIN_RESULT_GAMES`, `_CACHE_MIN_ROWS`, `_IMPORT_MIN_GAMES` | 1000, 100, 20000, 100, 500, 50 | |

## 5. Steps

1. SQL file and `health_check.sh` wiring.
2. Tests (serial run of the file; the full suite comes with the gate).
3. Prod: the old inline SQL and the new file back to back for a, b, c (AC-2); one full
   `bin/health_check.sh` run (AC-1); the `\timing` lines (AC-11); every new line read (AC-10).
4. Prompt, close-phase skill, changelog, `UAT.md`.
5. `/close-phase`: review with the four named claims, `SUMMARY.md`, `STATE.md`, full gate,
   squash-merge through a temp branch and a fast-forward of `main`.

## 6. Seen on the way, not part of this phase

- Canary b is likely to warn again at the next health check: one `[]` missed line without a
  node-0 pv sits in the current window. The cause found on 2026-12-04 (a duplicate analysis
  written over a completed game) is fixed on `main` and not deployed yet.
- 30 of 169,518 position rows break the documented invariant "phase = 2 if and only if
  `endgame_class` is set". Not looked into.
- 25 non-last rows hold a stored line and no best move (the seed read these as clean).
