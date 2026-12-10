---
id: SEED-261202-e4n
status: closed
closed: 2026-12-10
promoted_to: Phase 281
promoted: 2026-12-09
planted: 2026-12-02
planted_during: review of SEED-261202-k8r (its D6); the owner chose to keep the readers unchanged there and capture this separately
discussed: 2026-12-09 (explore discuss step; decisions below, ready for promotion)
trigger_when: Met 2026-12-09. SEED-261202-k8r's repair is finished on prod and benchmark (DATA-GAPS #20 done, benchmark report regenerated 2026-12-09)
scope: One phase, one release. Backend writer (entry pass, remote entry-submit endpoint), every "is the entry eval there?" check, the readers, a data move of entry rows on prod, benchmark and dev (no engine work beyond the half-finished games), a full benchmark regeneration and a refresh of every zone constant derived from entry evals. User-visible endgame and opening numbers move. Writes prod data, so the higher-effort review and a DATA-GAPS entry apply
---

Promoted: 2026-12-09 to Phase 281 (`phases/281-strict-entry-eval/`, branch `phase/281-strict-entry-eval`).

# SEED-261202-e4n: One stored eval convention (post-move everywhere), and readers that take the eval of the entry position

Every metric built on the "eval at middlegame entry" or "eval at endgame entry" reads the eval stored on the entry
row. For most games that eval is one move late. The cause is that `eval_cp` holds two conventions: the entry pass
stores the eval of position P on row P, every other writer stores it on row P-1. This seed removes the second
convention from the stored data and moves the readers to row P-1.

## Why This Matters

Row P of `game_positions` describes position P, the board before move P (`zobrist.py` classifies `phase` and
`endgame_class` before the push). The eval stored on row P is post-move in lichess-eval games and in fully analysed
engine games: it is the eval of position P+1, after the first move of the phase. Only entry-only games (import-time
entry pass, no full pass yet) hold the eval of position P on row P.

So "the user entered the endgame at +3" is today judged after the first endgame move. A user who throws the
advantage on that move is not counted as a failed conversion; the span is filed under parity. An opponent blunder on
that move files the user under conversion.

Measured on prod (2026-12-02, 6,000 recent engine games, spans grouped as the readers do): the
conversion/parity/recovery bucket (threshold 100) differs between position P and position P+1 in 7.7% of 1,655
spans, against a noise floor of 1.9% (same position, depth-15 against 1M nodes). Roughly 6% of endgame spans are
filed in the wrong bucket. The effect on the middlegame-entry avg-eval pillar is not measured.

The off-by-one defects of 2026 (SEED-044 in June, the study samplers in August, the lease and hole test in
SEED-261202-k8r, the readers here) share a cause: `eval_cp` on a row means "after this move" or "before this move"
depending on which pass wrote it, nothing on the row says which, and every consumer works it out for itself.

## What Was Established (2026-12-09)

- **History.** SEED-044 / Phase 117.1 (June 2026) found the full engine pass storing pre-move, chose "post-move
  storage everywhere" and migrated those rows. The entry pass was left no-shift. Since then the only pre-move rows
  are the 2 to 6 entry rows per game written by the entry pass, in games the full pass has not reached. No game
  stores all its evals pre-move.
- **Prod mix** (`games`, 1.19M): 1,032,024 engine full pass done, 117,639 lichess-eval (all also stamped
  `full_evals_completed_at`), 36,087 unstamped. Of the unstamped: 31,736 entry-only, 4,044 with no eval, 211 half-
  finished full pass. Unstamped games are recent backlog, not old games (23,069 played in 2025, 5,478 in 2024).
  On prod the pre-move rows are transient: the full pass rewrites every row post-move when it arrives.
- **Benchmark mix** (2.77M): 1,913,077 unstamped non-lichess (about 93% entry-only by a 1/32 sample, 0.5% half
  finished), 129,070 lichess-eval without the full-pass stamp, 512,785 lichess stamped, 212,226 engine stamped. So
  about 64% of benchmark games hold position-P evals on row P while prod is about 97% post-move: today prod user
  numbers (mostly one move late) are compared against zones built mostly at the entry position. The fix aligns the
  two; expect the zones to move less than the user numbers.
- **Row P-1 in fully analysed games** (prod, 20k recent stamped games): no counted endgame span and no middlegame
  entry sits at ply 0. Row P-1 is NULL only when the span is a single last row (211 of 16,492), which the 6-ply span
  minimum (`ENDGAME_PLY_THRESHOLD`) already excludes. 1,581 prod games start from a custom position
  (`initial_fen IS NOT NULL`); only those can have an entry at ply 0.
- **Lichess rows filled by the entry pass.** `_collect_target_specs` skips plies "where lichess %eval already
  populated eval_cp or eval_mate", testing row P. 416 of 2,174 counted spans (3,000 recent lichess games) sit in games
  with fewer `%eval` tags than moves, mostly the final move. Whether an entry row was ever filled this way needs a
  PGN parse.
- **The lag was never a decision.** The `stats_repository` docstring ("eval AFTER that move") came from quick task
  261115-ntq (2026-11-15) and described the data as it was.
- **The entry pass writes only `eval_cp`/`eval_mate`** (no `best_move`, `eval_entry.py` batched UPDATE) and also
  classifies flaws from the rows it wrote (`classify_game_flaws`).

## Settled Decisions (2026-12-09)

Owner's answers:

- **D1. Strict entry eval everywhere.** Endgame span entry, the LEAD next-span entry, the middlegame-entry pillar
  (subquery and LATERAL), the benchmark scripts. Nothing depends on the lag.
- **D2. One stored convention: the eval of position P lives on row P-1, in every game.** The owner wants a clean
  single convention in the stored data, not a provenance rule in the readers. The entry pass and the remote
  entry-submit endpoint write onto row P-1 (workers keep submitting by position ply, the server shifts, no worker
  release). Readers read row Q-1 for the eval of position Q with no per-game branch. A small accessor (one Python
  helper, one SQL fragment) still names the rule in one place, but holds no logic beyond the shift.
- **D3. An entry at ply 0 stores no entry eval** (no row P-1 exists; custom-start games only) and reads as NULL.
- **D4. Lichess rows the entry pass filled are cleared, not moved.** When lichess left move P without an `%eval`,
  the entry pass wrote the eval of position P onto row P. Row P-1 already holds lichess's eval of position P, so the
  entry value is a duplicate, and the eval of position P+1 is missing. Because row P looks filled, the full pass
  (which preserves lichess evals and fills only empty rows) never supplies it: a stored-data gap, not only a reader
  problem. The move script sets row P back to NULL so the existing hole handling fills position P+1. The phase
  measures the count with a PGN parse on a sample (identify rows: lichess `%eval` absent for move P, row P non-NULL)
  and registers a DATA-GAPS entry if any exist. (Owner agreed 2026-12-09.)
- **D5. Half-finished full-pass games** (211 on prod, about 0.5% of unstamped benchmark games) cannot be shifted
  blindly, since the entry row may already hold a post-move value. Their evals are cleared and the games re-queued
  for the full pass. Small engine work.
- **D6. Same phase, one release.** Writer, checks and readers switch together; an idempotent move script runs on
  prod right after the deploy and once more to catch rows the old code wrote during the deploy window. Between the
  deploy and the script, unmoved entry-only games read NULL at row P-1 and count as parity for a few minutes (about
  3% of prod games). The benchmark and dev run the same script. The earlier three-release rollout was more cautious
  than needed.
- **D7. Query cost.** Measure on the heaviest prod user before choosing the SQL shape. Row P-1 lies outside the
  span, so the endgame readers lose their index-only scan on `ix_gp_user_endgame_game`. Above +25% on the endgame
  overview query, use a LATERAL first-row lookup over the primary key, as `middlegame_entry_lateral` does.
- **D8. Release and spot-check.** Not in the same release as Phase 252's flaw-zone refresh, so the two shifts can be
  told apart. CHANGELOG bullet names the shift (conversion/parity/recovery rates, Endgame Skill, opening avg eval).
  Owner spot-check before merge: before/after for a sample of users including user 28, and the benchmark zones.

Defaults settled by Claude, overridable:

- The phase opens with a grep inventory of every reader and writer of entry evals (the LLM payload and the
  time-pressure-at-entry code may read them too), so the list below is a starting point, not the scope boundary.
- The Phase 271 ground-truth pipeline test (D-17) keeps its expected convention in one helper; it moves together
  with the writer.
- A canary line in `bin/health_check.sh` for "no unstamped game holds an eval on an entry row P without one on row
  P-1" (the old convention coming back), per the close-phase rule for pipeline-written columns.
- No grep lint for `ply +/- 1`: most such arithmetic is legitimate (the flaw at N and its refutation at N+1, clocks
  at entry+1, the move explorer's next-ply join). The single convention plus the ground-truth test cover the risk.

## What Changes

Writers (store position P's eval on row P-1):
- `app/services/eval_entry.py` (entry targets, batched write, entry-pass flaw classification);
- `app/routers/eval_remote.py::entry_submit_eval` (ply mapping);
- `app/services/import_service.py` (Stage 5c covered-game gate).

Checks for "is the entry eval there?" (look at row P-1):
- `_collect_target_specs` (also the lichess `%eval` skip), the entry claim and pending-pick SQL
  (`eval_drain.py`), the import-time covered-game gate, the canaries that read entry evals, the benchmark entry-eval
  scripts.

Readers (read row P-1):
- `app/repositories/endgame_repository.py` and `app/services/canonical_slice_sql.py`
  (`array_agg(eval_cp ORDER BY ply)[1]` per span, plus the `LEAD()` next-span entry eval);
- `app/repositories/stats_repository.py` (`middlegame_entry_subquery`, `middlegame_entry_lateral`, fix the
  docstring);
- `scripts/benchmarks/sql.py` and `scripts/benchmarks/entry_eval.py`.

Data: an idempotent move script, on prod, benchmark and dev, with three cases:
- entry-only games: shift the entry rows from row P to row P-1. In these games row P-1 is always NULL, so nothing is
  overwritten and nothing is lost (except a ply-0 entry, D3). Shift each game's rows in one UPDATE that reads the old
  values, so adjacent entry rows (entries at ply 20 and 21) do not overwrite each other;
- lichess-eval games with entry-filled rows: clear row P (D4);
- half-finished full-pass games: clear and re-queue (D5).

DATA-GAPS entry for the reader gap, and one for the lichess rows if D4's count is non-zero.

How the conventions coexist today: a game holds one convention at a time. The entry pass fills only the 2 to 6
entry rows of an otherwise empty game; when the full pass arrives it rewrites every row post-move (row P's entry
value is overwritten by the eval of P+1, the eval of P is recomputed onto row P-1), so the switch loses nothing. The
only true mixes are the transient half-finished games (D5) and the lichess rows (D4).

Afterwards: full benchmark regeneration and refresh of every zone band, percentile anchor and LLM zone bound derived
from entry evals.

## Open Questions

Only what needs evidence the phase produces:
- **Count of lichess entry rows filled by the entry pass** (D4), from a PGN parse on a sample.
- **Query cost** (D7), measured on the heaviest prod user.
- **Size of the user-visible shift** (D8), before and after for a user sample and the benchmark zones.
- **Entry-only games stay at depth 15.** Their numbers still move a little when the full pass arrives; this seed
  removes the one-move jump, not the depth difference. No action.
- **Studies and scripts that pair a FEN with a stored eval** follow their own per-row rule (memory: two eval ply
  conventions). After the move they can drop that rule; in scope only if they import the changed readers, otherwise a
  follow-up.

## Related

- `.planning/seeds/closed/SEED-044-flaw-eval-offbyone-engine-games.md`: the June 2026 off-by-one and the
  "post-move storage everywhere" decision this seed completes.
- `.planning/seeds/closed/SEED-261202-k8r-incremental-lease-skips-lose-lines-and-entry-flaws.md`: D6 and the section
  "Entry-eval readers" hold the code read and the first measurement.
- `.planning/DATA-GAPS.md` #20 (done) and the "one accessor" prevention line.
- Benchmarks: `reports/benchmark/benchmarks-latest.md` and the `/benchmarks` skill.
