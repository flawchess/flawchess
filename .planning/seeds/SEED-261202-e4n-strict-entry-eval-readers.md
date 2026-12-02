---
id: SEED-261202-e4n
status: dormant
planted: 2026-12-02
planted_during: review of SEED-261202-k8r (its D6); the owner chose to keep the readers unchanged there and capture this separately
trigger_when: After SEED-261202-k8r's repair is finished on prod and benchmark, so the reader change meets uniform data and the benchmarks are regenerated once more on a clean base. Not before
scope: One phase, backend and benchmark scripts, no engine work and no data migration. Reader change in four places, tests, a full benchmark regeneration and a refresh of every zone constant derived from entry evals. User-visible endgame and opening numbers move
---

# SEED-261202-e4n: Read the strict entry eval (the position at entry, not one move later)

Every metric built on the "eval at middlegame entry" or "eval at endgame entry" reads the eval stored on the entry
row. For most games that eval is one move late.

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

## The Idea

Readers take the eval of position P:
- from row P-1 when the game's rows are post-move (lichess-eval, or `full_evals_completed_at` set);
- from row P when the game is entry-only.

Readers to change (all read row P with no provenance branch today):
- `app/repositories/endgame_repository.py` and `app/services/canonical_slice_sql.py`
  (`array_agg(eval_cp ORDER BY ply)[1]` per span, plus the `LEAD()` next-span entry eval);
- `app/repositories/stats_repository.py` (`middlegame_entry_subquery`, `middlegame_entry_lateral`, docstring says
  "eval AFTER that move");
- `scripts/benchmarks/sql.py` and `scripts/benchmarks/entry_eval.py`.

No engine work: the eval of position P already exists on row P-1 for every post-move game. Afterwards the
benchmarks are regenerated in full and every zone band, percentile anchor and LLM zone bound derived from entry
evals is refreshed.

## Open Questions

- **Is the one-move lag wanted anywhere?** The `stats_repository` docstring states it as the convention. Check
  whether that was a decision or a description of what lichess data happened to give.
- **Row P-1 missing or NULL.** A Path C hole on row P-1, or an entry at the first row of a game that starts from a
  custom position. Decide the fallback (row P, or no eval and therefore parity).
- **Mixed rows in lichess-eval games.** The entry pass fills row P no-shift when lichess left that row without an
  %eval. Such a row sits in a post-move game but holds the eval of position P. Count them and decide the rule.
- **Query cost.** The endgame readers get the entry eval from an index-only scan on `ix_gp_user_endgame_game`
  (`INCLUDE (eval_cp, eval_mate)`). Row P-1 lies outside the span (other `endgame_class` or none), so it needs an
  extra primary-key lookup per span. Measure on the heaviest user before choosing the SQL shape.
- **Entry-only games stay at depth 15.** Their numbers still move a little when the full pass arrives; this seed
  removes the one-move jump, not the depth difference.
- **Size of the user-visible shift.** Before and after for a sample of users (conversion, parity and recovery
  rates, Endgame Skill, opening avg eval), and for the benchmark zones, as the owner spot-check before merge.
- **Studies and scripts that pair a FEN with a stored eval** follow their own per-row rule (memory: two eval ply
  conventions); they are out of scope unless they import the changed readers.

## Related

- `.planning/seeds/SEED-261202-k8r-incremental-lease-skips-lose-lines-and-entry-flaws.md`: D6 and the section
  "Entry-eval readers" hold the code read and the measurement. Its repair must be finished first.
- Benchmarks: `reports/benchmark/benchmarks-latest.md` and the `/benchmarks` skill.
