# Phase 275: canaries for values that contradict each other (SEED-261206-c9k)

First cut of SEED-261206-c9k. Promoted 2026-12-06 on the owner's "go ahead" for the three
checks and the rotating sample, with one condition: the queries must not take long.

## Problem

Canaries a to j read whether values are there, on engine games analysed in the last 24
hours. They do not read whether stored values agree with each other, and they never read a
game again after its day. Incidents 21 (mate depth from a cut line), 19 (mate read from the
wrong row) and 16 (engine evals written over lichess evals) had no canary. A repair or a
retag that damages old games moves no stamp and is unread.

## Decisions

- **D-1 Three checks of stored values against each other, in one block.**
  - k: the flaw classifier's rule (expected-score drop, mate ladder) in SQL on the stored
    evals, against the `game_flaws` rows. Three lines: implied and no row, row and not
    implied, other severity.
  - l: a mate tag against the mate score of the position its line starts from (row `ply`
    for an allowed tag, row `ply - 1` for a missed tag) and its depth. A third line is the
    share of flaws that walk into a forced mate and carry a mate tag, as a minimum.
  - m: every stored eval of a lichess-eval game against the `[%eval]` comment of its move
    in the PGN (the n-th move of the movetext is row n - 1; a move without a comment is not
    judged), both sides clamped like the import clamps (10,000 cp, mate 200). A PGN that
    gives no eval, an eval that is not a number, or another number of moves than the game
    has is counted on its own line. The movetext is split at its blanks and read token by
    token; no regular expression runs over the PGN.
  One statement, because all three read the same position rows. Reason for these three: they
  are the ones DATA-GAPS lists as "canary: none", and all read zero on healthy data.
- **D-2 Populations.** The day's engine games, the day's lichess-eval games, attempt-cap
  games (info only), and "older": every analysed game whose `id` modulo
  `CANARY_SAMPLE_MODULUS` equals the day number, whatever its stamps. The older sample is the
  only reader of games after their day. Guests are excluded as everywhere.
- **D-3 The sample is sized by its cost.** An old game is read cold: 4.6 ms a game on prod.
  One in 3,000 is about 380 games, 1.4 s. One in 500 took 10.5 s and was dropped. A slice
  comes round every 3,000 days: the sample notices damage in a few percent of old games
  within days and cannot find a single damaged game.
- **D-4 Per game, by primary key.** The first form (one window over all rows, a hash full
  join) sorted twice on disk and took 13.7 s. The block now does everything inside a lateral
  per game: the primary keys return rows in ply order, so there is no sort or hash across
  games.
- **D-5 Verdicts.** Zero tolerance on the day for k, l (the two tag lines) and m: all read 0.
  On the older sample the three k lines are info and the share of games with a k finding is
  judged (above 2%, from `CANARY_MIN_GAMES` games on), because June-2026 games hold known
  leftovers (0.34% of sampled engine games). l and m stay zero-tolerance on the older sample
  (0 of about 2,000 tags, 0 of 2,483 evals). Thresholds are provisional like the Phase 272
  ones. The two tag lines of l are judged for engine games only (review finding 3): in a
  lichess-eval game the score is lichess's and the line is our engine's, and on prod 22 of
  2,906 mate tags of such games fail the rule in 14 days (5 on a centipawn score, 16 with
  another depth, 1 missed tag on a centipawn score). There the lines print info.
- **D-6 The mate-tag rule accepts a whole short line.** Depth must be 2 x mate distance - 2,
  or the last ply of a stored line that ended before the 12-ply cap. Two old prod tags have
  such a line (a mate found shorter than another search's score said). The relaxed rule
  still reports all 11 unrepaired incident-21 tags in the benchmark sample (depth 11 on a
  12-ply line).
- **D-7 The rule's constants are parameters, held by tests.** K, the two drops, the two
  ladder steps, the two clamps and the line cap are `CANARY_*` constants that must equal the
  Python ones; the mate motif ids are literals in the SQL. Tests compare each with the code,
  and run the SQL on games whose flaws come from `_run_all_moves_pass` (random evals and one
  transition per branch), so a rule that drifts fails even when the constants match.
- **D-8 The existing canary tests do not run this block.** Their baseline places flaws by
  hand on evals that do not imply them, which is what k reports. The block has its own
  module with a classified baseline.
- **D-9 The June leftovers get no numbered incident.** They look like the population
  already listed under "Known gaps without a repair" (1,229 June games with count
  mismatches); cause not established. That bullet is extended. Owner's call whether to
  repair.

## Deferred

Everything under "Not built yet" in SEED-261206-c9k: the incident-6 line, lichess-eval lines
for a, e and j, an endgame-entry line for c, impossible stamps, `game_best_moves` fill, hole
rate per worker, the checks as a repair exit gate, benchmark on demand, a sampled API check.
A repair of the June games.

## Acceptance criteria

1. The SQL rule and the classifier agree on every flaw. Tests
   `test_sql_rule_agrees_with_the_classifier_on_random_evals`,
   `test_sql_rule_agrees_with_the_classifier_branch_by_branch` (one transition per branch,
   the ladder steps at their exact values, rows without an eval),
   `test_the_branch_list_covers_every_outcome`.
2. k reports a deleted flaw row, an added one, another severity, rewritten evals, shifted
   evals, flipped signs, a row without an eval, a gap in the plies and a flaw without a
   position row, each on the right line. Tests under "Canary k: what it reports".
3. l reports a depth from a line cut at the cap, a mate read from the neighbouring row, a tag
   without a mate score or with the other side's, for every mate motif, and is quiet for the
   mating move's index and for a whole short line. A falling share of tagged mate flaws
   warns. Tests under "Canary l".
4. m is quiet for equal evals including both clamps (positive and negative), a comment
   with a depth, a clock before the eval, a move without a comment mid-game and a stored
   value from before the import clamp. It reports one differing eval of each kind, engine
   evals over a lichess-eval game, a PGN eval beyond the rows, and a PGN it cannot match to
   the rows; engine games are not read. Tests under "Canary m".
5. Populations: guests are not read, attempt-cap games never warn, an old game is read only
   in its slice, a game of the day in the slice is counted once, the share of older games is
   judged at its threshold and floor. Tests under "Populations".
6. The constants in the script equal the Python ones and the motif ids equal the detector's
   mate family. `test_classifier_constants_in_the_script_equal_the_python_ones`,
   `test_mate_motif_ids_in_the_sql_are_the_detectors_mate_family`.
7. The file still passes the heredoc rules with the block in it (one statement, no write
   keyword, placeholders equal constants). The static tests of
   `tests/test_health_canaries.py`.
8. Every mutation of the block's SQL fails a test, except ones that change no output.
   `spike/mutate_canary_sql.py` in this folder holds the list and runs it; result in
   SUMMARY.md.
9. On prod the block runs in about 2 s warm and under 4 s on a slice never read before, the
   canary section stays under its 10 s budget, and every new line reads ok, info or low n.
   `bin/health_check.sh` from the phase checkout, and one EXPLAIN ANALYZE with another slice.
10. Unrepaired data is reported: the block's rule run by hand on the benchmark DB reports the
    incident-21 tags. Manual query, result in SUMMARY.md.
11. The morning prompt says how to read k, l, m and an "older" line. Manual read of
    `bin/morning_health_check.prompt.md`.
12. Owner leg, after the merge: the first week of morning reports. Thresholds are reset with
    the Phase 272 ones (UAT.md).

## Independent review, 2026-12-06

One fresh reviewer with nine named claims to attack, read-only. k held: the SQL rule against
the classifier on 59,559 eval pairs, no difference. Findings and what was done:

1. m mapped the n-th COMMENT to row n - 1; a PGN with a comment missing mid-game (dev game
   397775, a 2016 lichess game) shifted every later eval: 89 of 100 "differ". Fixed: the
   movetext is read move by move. A first fix with one regular expression per move was
   right and slow (9 ms a PGN on prod, about 5 s on a day with 600 lichess-eval games); the
   token split takes 0.8 ms. Prod, 7 days: all 4,015 lichess-eval PGNs give exactly
   `ply_count` moves, 0 of 296,408 evals differ.
2. m clamped only the PGN side; rows imported before the clamp (2026-04-30) hold raw values
   (16 dev games). Fixed: both sides clamped. The mutation run then showed that `greatest`
   and `least` skip a NULL, so a missing stored eval read as the clamp value and equalled a
   PGN eval beyond the clamp. Fixed with an explicit NOT NULL, and tested.
3. l assumed score and line come from one search, which is false for lichess-eval games.
   Fixed by D-5 (info there). The reviewer also reproduced a detector defect: a mate tag
   booked for the side that is being mated (dev game 437167, ply 135). Not fixed here;
   registered in DATA-GAPS "Known gaps" and in the seed.
4. The morning prompt named a column that does not exist. Fixed.
5. No test pinned the ladder steps at exactly 700 and 999, the missed tag with the other
   side's mate, the negative clamps, CANARY_NOT_BEFORE, or the two windows. Tests added,
   and the mutation list extended by those cases.
6. m read `ok` at 0 of 0 when no comment was parsed. Fixed: the "PGN gives no eval or
   another number of moves" line.
7. One test could fail on the calendar day its sequence id equals the day number. Fixed
   with an explicit id.
8. Doc nits. Fixed.

Not acted on: the psql call has no `statement_timeout` and the day's populations grow with
an import burst (both predate this block).

## Second cut, 2026-12-06: lichess-eval lines, n, o, p, q and a larger sample

After the first cut the owner raised the time budget of the whole canary section from
about 10 s to 300 s and asked which of the measured checks to build now. Go-ahead for items
1 to 5 of the seed's "Not built yet" list, the sample at one in 500, windows left at 24 h.
Same branch, second commit.

### Decisions

- **D-10 The sample is one in 500** (supersedes D-3 and the 10 s of AC-9). About 2,300
  games a day, every game comes round in 500 days, 10.4 s. Time would allow one in 100. The
  limit is the buffer cache: a cold game pulls about 136 kB of pages, so one in 500 passes
  about 310 MB a morning through 2 GB of `shared_buffers`, one in 100 about 1.5 GB.
- **D-11 Windows stay at 24 h.** A 72 h window would close the weekend blind spot and
  repeat every zero-tolerance finding on three mornings. Not changed.
- **D-12 Lichess-eval games get the position-row lines** (e, i, j.1, j.3) in the same scan,
  as a third population, plus a best-move line that is canary a for them (canary a itself
  stays engine-only, so its three existing lines do not change). Attempt-cap games of either
  kind stay in "attempt cap". The `e` line has its own threshold (0.2%) and a floor
  (`CANARY_MIN_EVAL_ROWS`): a lichess analysis can stop before the game ends (32 of 283,876
  rows in 7 days, 16 in each of two games), and a stored eval that differs from a PGN eval
  is already a zero-tolerance finding of m. j.1 and j.3 use the engine thresholds (7 days:
  gap +40 cp against a minimum of 15, resignations 98.5% against 80, mates 1,066 of 1,066).
- **D-13 Canary n reads every game, not a window.** Scans of `games`; guests are read too,
  the invariants hold for every row. Seven judged lines at zero tolerance (all read 0 of
  1,171,919):
  - results without evals (three lines): a stamp of a pass that runs after the full-eval
    pass, accuracy/ACPL, or flaw counts on a game without the full-eval stamp whose position
    rows hold no evals (fewer than `CANARY_ANALYSED_MIN_EVAL_PCT` = 25% of the rows before
    the final-position eval). Incident 17's shape. The first form ("without the stamp") was
    wrong, see the review below: a game waiting for another round keeps the results of the
    round before. Those games are counted on a fourth line that is not judged. Position
    rows are read for the flagged games only (none on a quiet morning, the queue on a busy
    one).
  - the full-eval stamp without the entry stamp; the time-control bucket against the
    duration rule (three boundaries as constants, held against `parse_time_control` by a
    test); a lichess-eval stamp on a game from another platform; a checkmate with a drawn
    result among chess.com and lichess games (a pasted PGN takes its result from a header).
  Dropped after the review: "the best-move stamp without the line stamp" (the daily resweep
  clears the line stamp and leaves the best-move stamp by design).
- **D-14 Canary o reads the imports of the window only**, guests included. Old games are
  left out: the incident-16 repair took `lichess_evals_at` off 3,586 games on purpose, and
  incident 6's backfill was never run. The PGN is read inside a CASE, so only the lichess
  imports of the window are detoasted.
- **D-15 p and q print numbers without a verdict.** p: stamped games without a best-move
  row (3.7% on the day; they are short games, 7 days: median 13 plies against 61, so the
  share is expected) and rows that cannot be (0 of 16,208). q: flaws at the first row of an
  endgame span against the two plies after it (128, 162, 149 of 1,279 entries). Compared
  with the plies AFTER the entry only; the two before differ for chess reasons. An entry
  needs two moves after it, so the three lines share one denominator. Thresholds after a
  week of readings (UAT.md).
- **D-16 The game-row block has its own test module and is not run by the others.** It
  reads every game of the test database, also rows other modules left behind; its module
  deletes those inside its rolled-back session first.

### Not built in this cut

Hole rate per worker (`worker_heartbeats` has lifetime counters only, so it cannot show last
night), the checks as a repair exit gate, benchmark on demand (Phase 272 D-03), a sampled
API check (D-07), the mate-tag fix for the mated side (a detector change and a retag).

### Acceptance criteria

13. Lichess-eval games have their own position-row lines: a missing best move, a missing
    eval (own threshold, own floor, engine line unchanged), an eval on the final row, a row
    with cp and mate, sign-flipped evals and a checkmate without its mate score each warn on
    the lichess-eval line only; the population follows its own window, not the engine start
    date, and leaves out guests and attempt-cap games. Tests under "Lichess-eval lines of
    the position-row block" in `tests/test_health_canaries_game_rows.py`.
14. n reports each of its seven cases on its own line, for every column of a column group,
    at any age and for guests, and stays quiet on the healthy baseline; one case among many
    games still warns. A game with evals on a quarter of its rows or more that keeps results
    without the stamp (retry, resweep, lichess import) is counted on the line that is not
    judged, and the final-position rows do not count as evals. The bucket rule agrees with
    `parse_time_control` at every boundary. n and o each follow their own threshold. Tests
    under "Canary n".
15. o warns on a lichess import of the window with an eval comment and no stamp, and does
    not count a PGN without an eval comment, another platform or an older import. Tests
    under "Canary o".
16. p and q count what their labels say and never print a verdict other than info or no
    games. Tests under "Canary p" and "Canary q".
17. Every mutation of the new SQL fails a test, except ones that change no output.
    `spike/mutate_canary_sql_cut2.py`.
18. On prod every new line reads ok, info, low n or no games, and the canary section stays
    far below 300 s. `bin/health_check.sh` with the phase's canary file.
19. The morning prompt says how to read n, o, p, q and the lichess-eval lines, and carries
    the 300 s budget. Manual read of `bin/morning_health_check.prompt.md`.

### Independent review of the second cut, 2026-12-06

One fresh reviewer with seven named claims to attack, read-only, no prod access. It ran the
real pipeline functions against the n SQL and the whole suite serially (7,485 passed).

1. **n fired on states the pipeline produces by design** (four of eight lines). Reproduced
   by the reviewer with `_flush_batch`, `_full_drain_tick` and `resweep_holed_games`:
   - a lichess import with analysis stores lichess's own mistake and blunder counts and
     has no full-eval stamp until our line pass reaches it;
   - an analysis that leaves holes (Path B) writes counts, blobs and the Maia stamps before
     the stamp, and waits up to four more rounds;
   - the daily resweep clears `full_evals_completed_at`, `full_pv_completed_at` and the
     attempts, and leaves every later stamp and the counts.
   The reading of 0 of 1.17M was taken with every queue empty. Fixed by D-13: the three
   lines now ask for results on a game whose rows hold no evals, the line-stamp line is
   gone, and games waiting with results are shown without a verdict. Confirmed by me in
   `eval_drain.py` (the resweep's UPDATE) and `normalization.py` (the lichess counts).
2. **A pasted PGN with a wrong result header** made "checkmate with a drawn result" warn
   for good (`normalize_pasted_game` takes the result from the header). Fixed: the line
   reads chess.com and lichess games only.
3. A narrow race for "full-eval stamp without the entry stamp" (a full analysis landing
   before the entry pass, seconds to minutes, not reproduced). Not changed in SQL; the
   morning prompt says a game imported in the last hour is not a finding.
4. **Mutants that survived the tests** although they change prod output: the lichess-eval
   window on another stamp column, a floor on the new best-move line, that line on the
   missing-eval threshold, n lines on o's threshold, guests left out of p. Tests added for
   each, and the mutants added to the list.
5. Doc errors: a wrong test file named in `bin/health_check.sh`, no reading rule for two n
   lines, the window note in the file header. Fixed.
6. q counted entries on the last two rows, whose "after" plies cannot hold a flaw. Fixed:
   an entry needs two moves after it.

Held: o against the import (the stamp is set from lichess's analysis block; if that and the
PGN comment ever diverge, o firing is the incident-6 condition), no existing line changed
(HEAD's file and the new one printed identical engine and attempt-cap lines on dev), p and
q count what they say, the DELETE of foreign games in the test helper is safe (no RESTRICT
foreign key, 0.065 s on the suite's leftovers), the file runs through a real unquoted
heredoc into a read-only psql.

**Follow-up round on the reworked n** (same reviewer, six claims). The three states of
finding 1 now read on the line that is not judged (re-run by the reviewer). New findings:

- A round that fails on more than half of the plies still landed on the judged stamp line
  (the Maia stamps have no coverage gate; reproduced with 12 of 20 searches failing).
  Failed rounds on dev left holes on 20 to 44% of the rows, so 50% had little margin. The
  share is now 25%: of 6,556 sampled prod games without the stamp, one holds evals on 10%
  of its rows or more, so the lower value costs no sensitivity. What is left (a round that
  fails on more than 75% of the plies, a lichess import of more than 800 plies) is named
  in the morning prompt as "not a finding unless it is still there the next morning".
- The prompt told the reader to look at `full_eval_attempts > 0`; a first remote round is
  free and the resweep resets the counter. Reworded.
- Two predicates no test pinned (one more row left out; a game with a single row). Test
  and mutants added.
- A lichess game with an analysis block and no eval comment in the PGN would warn on the
  counts line (not known to occur; a right WARN). Named in the prompt.

Not acted on, for the owner: the reviewer reads `resweep_holed_games` as having no guest
filter while the full-eval queue never picks guests, so a guest's re-armed game would stay
without its stamp. Read only, not reproduced; prod holds no such game today (the "waiting
with results" line reads 0 of 32,875).

## Progress, 2026-12-06

Built on `phase/275-consistency-canaries` (worktree `../flawchess-275`), with the review's
findings fixed. Evidence so far, to go into SUMMARY.md at the close:

- Tests: `tests/test_health_canaries.py` and `tests/test_health_canaries_consistency.py`,
  188 passed (AC-1 to AC-7).
- Mutation run (AC-8): 100 single changes to the block's SQL, 99 fail a test. The one left
  changes no output: carrying the PGN of engine games too, which only costs time.
- Prod (AC-9), `bin/health_check.sh` from the phase checkout, three runs after the last
  change: the block 1.9 to 2.1 s, the canary section about 5.5 s. A slice never read before
  took 3.3 s (measured before the PGN check was rewritten; the rewrite reads the same rows).
  All 34 lines read ok, info or low n: engine k 0 of 13,038, l 0 of 1,044 and 0 of 407,
  81% tagged; lichess-eval k 0 of 320, m 0 of 4,217, 0 of 76 PGNs unparsed; older engine
  0 of 339 games, l 0 of 191 and 0 of 58; older lichess-eval m 0 of 2,483.
- Benchmark by hand (AC-10): the mate-tag rule reports 11 of 251 allowed tags in a 1-in-300
  sample, with and without the whole-short-line exception.
- AC-11: reading rules for k, l, m and the older lines are in the morning prompt.

Open before the merge: SUMMARY.md, the pre-merge gate, the squash-merge (owner's call).
AC-12 is in UAT.md. The canaries go live with the merge to `main`: the morning check runs
`bin/health_check.sh` from the main checkout, no deploy is needed.
