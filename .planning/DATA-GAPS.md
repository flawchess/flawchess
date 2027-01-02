# Data gaps: incident register

Kept by hand. One entry per bug or oversight in the import and analysis pipeline that left stored data missing,
wrong or incomplete and needed (or still needs) a repair. Feature backfills of new columns are not incidents and
are not listed. First written 2026-12-05 from `.planning/` (seeds, phases, quick tasks, debug notes, STATE),
`reports/` and the operator state in `temp/`.

"Prevention" is a judgement written after the fact, not a recorded decision. "Not recorded" means the planning
docs do not say; nothing was guessed. Canary letters refer to `bin/health_canaries.sql` (Phase 271: a, b, c;
Phase 272: d to j; Phase 275: k, l, m, which also read a daily slice of all older games, and n to q), read by the
daily morning health check on prod only. The benchmark DB has no daily canary
(Phase 272 D-03).

**Adding an entry:** take the next number and put it on top of the overview table and of the Incidents section.
Fields: seed / phase links, discovered (date and how), gap, size, cause (say whether it is one-ply-off),
prevention, DBs, fix, repair, canary, state. Update the State when a repair run starts, finishes or leaves residue.

## Overview

State: **open** (repair not finished), **running** (a repair run is live), **done**, **done, residue** (repaired
with a known remainder), **not repaired** (fixed going forward only).

| # | Incident | Discovered | One-ply? | DBs | Fix ran on | Phase / quick | Seed | Daily canary | State |
|---|---|---|---|---|---|---|---|---|---|
| 35 | [Black-to-move starts stored with swapped colors](#35-black-to-move-starts-stored-with-swapped-colors) | 2027-01-02 | no (color parity) | prod (benchmark not checked) | none | 293 | [n9t](seeds/SEED-261108-n9t-practice-position-vs-bot.md) | none | **done** 2027-01-02 (prod: 561 games repaired, 533 analysed again) |
| 34 | [Facepalm scores not re-done after two repairs](#34-facepalm-scores-not-re-done-after-two-repairs) | 2026-12-06 (counted), 2026-12-26 (measured) | no | both | single machine (ai-slim) | 271, #26 | none | none | **done** 2026-12-27 (prod: 228,853 games re-scored, 1,186 blunders got a score; benchmark: 35,544 and 7,791) |
| 33 | [Insufficient-material claims stored as unknown](#33-insufficient-material-claims-stored-as-unknown) | 2026-12-23 | no | prod, dev (benchmark not checked) | none | none (direct fix) | none | none | **done** 2026-12-23 (58 prod games, 2 dev) |
| 32 | [Flaw lines of a fat game written off](#32-flaw-lines-of-a-fat-game-written-off) | 2026-12-16 | no | prod (benchmark not checked) | none (1 game) | none (direct fix) | [073](seeds/closed/SEED-073-fat-game-flaw-blob-lease-500.md) | i (`[]` blobs, only when the day is small) | **fixed and repaired** 2026-12-16 (#556) |
| 31 | [Long lichess-eval games without evals past ply 200](#31-long-lichess-eval-games-without-evals-past-ply-200) | 2026-12-10 | no | prod (benchmark 0) | none | none | [t2h](seeds/closed/SEED-261210-t2h-lichess-eval-tail-past-ply-200.md) | k (lichess-eval, only when coverage < 0.90) | **fixed going forward** (#555); repaired 2026-12-15 (15 games) and 2026-12-19 (22), residue of last-move rows |
| 30 | [Lichess-eval rows the entry pass filled with a duplicate](#30-lichess-eval-rows-the-entry-pass-filled-with-a-duplicate) | 2026-12-09 | **yes** | both | single machine (Phase 281 move script) | 281 | [e4n](seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md) | none planned (needs a PGN parse) | **done, residue** (prod 2026-12-10; flaws not reclassified, SEED-261210-r5f) |
| 29 | [Entry readers one move late (two stored eval conventions)](#29-entry-readers-one-move-late-two-stored-eval-conventions) | 2026-12-02 (measured), 2026-12-09 (registered) | **yes** | both | single machine (Phase 281 move script) | 281 | [e4n](seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md) | s (old layout back) | **done** (prod 2026-12-10, canary s 0) |
| 28 | [Lease skips the #20 repair could not see](#28-lease-skips-the-20-repair-could-not-see) | 2026-12-08 | **yes** | both | single machine (ai-slim) | 271 | none | none (needs an engine to see) | **done**: prod 2026-12-08, benchmark 2026-12-09; retag 2026-12-09 |
| 27 | [Mate lines on a centipawn eval in June-2026 games](#27-mate-lines-on-a-centipawn-eval-in-june-2026-games) | 2026-12-08 | no (June class); the October case is #28 | prod (benchmark not checked) | none | none | none | l (older lines, 1% tolerance) | **not repaired** |
| 26 | [Flaw rows of an earlier analysis left on June-2026 games](#26-flaw-rows-of-an-earlier-analysis-left-on-june-2026-games) | 2026-09-27 (counts), 2026-12-06 (cause) | no | prod (benchmark not checked) | single machine (ai-slim) | none (direct fix) | none | k (older lines) | **done, residue**: 1,258 games re-derived 2026-12-06; 22 new flaws without lines; Maia re-score done 2026-12-27 (#34) |
| 25 | [Analysis data on games from an impossible start position](#25-analysis-data-on-games-from-an-impossible-start-position) | 2026-12-06 | no | prod (benchmark not checked) | none | none (direct fix) | none | e, f, b (on the day of a stamp) | **closed**: resweep fixed (deployed in #542), cleanup run 2026-12-06 |
| 24 | [Tier 4 cannot walk a line that starts at the final row](#24-tier-4-cannot-walk-a-line-that-starts-at-the-final-row) | 2026-12-05 | no | both | single machine (ai-slim) + fleet (tier 4) | 274 | [t3l](seeds/closed/SEED-261205-t3l-lichess-eval-terminal-refutation-line.md) | i | **done**: prod repair 2026-12-05, benchmark relink and tier-4 rebuild 2026-12-09 |
| 23 | [Last-move flaws of lichess-eval games have no refutation line](#23-last-move-flaws-of-lichess-eval-games-have-no-refutation-line) | 2026-12-05 | no | prod (benchmark not affected) | single machine (ai-slim) + fleet (tier 4) | 274 | [t3l](seeds/closed/SEED-261205-t3l-lichess-eval-terminal-refutation-line.md) | i (lichess-eval) | **done** (2026-12-09 reading: 0 NULL, 2 `[]` with a final-row pv, both game-over skips) |
| 22 | [Duplicate analysis written over a completed game](#22-duplicate-analysis-written-over-a-completed-game) | 2026-12-04 | no | prod | none (1 line) | (271 follow-up) | [d7q](seeds/SEED-261204-d7q-reanalysis-of-completed-games.md) (open case) | b | fixed going forward, 1 line **not repaired** |
| 21 | [Truncated forced mates got the wrong depth](#21-truncated-forced-mates-got-the-wrong-depth) | 2026-12-03 | no | both | single machine | none | none | l (since Phase 275) | **done**: prod 2026-12-04, benchmark retag 2026-12-07 |
| 20 | [Lease skips: lost flaw lines and entry-ply flaws](#20-lease-skips-lost-flaw-lines-and-entry-ply-flaws) | 2026-12-02 | yes (defect 2) | both | single machine + fleet (tier 4) | 271 | [k8r](seeds/closed/SEED-261202-k8r-incremental-lease-skips-lose-lines-and-entry-flaws.md) | a, b, c (q for the endgame entry: shown, not judged) | **open for benchmark blitz and bullet** ([t3b](seeds/SEED-261227-t3b-blitz-bullet-lane-repair-and-ranges.md)); prod and benchmark classical and rapid repaired and retagged 2026-12-07, benchmark report regenerated 2026-12-09, Phase 271 closed |
| 19 | [Forced-mate flag read the wrong eval row](#19-forced-mate-flag-read-the-wrong-eval-row) | 2026-11-22 | **yes** | both | single machine | quick 261122-kos | none | l (since Phase 275) | **done**: prod 2026-12-02, benchmark retag 2026-12-07 |
| 18 | [Short stored engine lines (1-2 plies)](#18-short-stored-engine-lines) | 2026-11-12 | no | both | single machine + fleet (tier 4) | 252 | [s4v](seeds/closed/SEED-261112-s4v-short-stored-engine-lines.md) | d | **open for benchmark blitz and bullet** ([t3b](seeds/SEED-261227-t3b-blitz-bullet-lane-repair-and-ranges.md)); prod done 2026-12-02, benchmark classical and rapid 2026-12-08, §5 tactic zones refit 2026-12-09 |
| 17 | [Platform accuracy in the computed columns](#17-platform-accuracy-and-acpl-in-the-computed-columns) | 2026-10-17 | no | prod | single machine (one UPDATE) | (SEED-202 fix) | [202](seeds/closed/SEED-202-phase-241-suspected-bugs.md) | i (partly), n (since Phase 275) | **done, residue** |
| 16 | [Lichess evals overwritten by the tier-4 claim](#16-lichess-evals-overwritten-by-the-tier-4-claim) | 2026-10-17 | no | prod | single machine | (SEED-202 fix, #427) | [202](seeds/closed/SEED-202-phase-241-suspected-bugs.md) | m (since Phase 275) | **done, residue** (lichess evals not restored) |
| 15 | [Short checkmates never classified](#15-short-checkmates-never-classified) | 2026-09-27 | partly | prod | single machine + fleet (tier 4) | quick 260927-ajg | none | f, k | **done, residue** (54 custom-start; 7 flaws of 6 lichess checkmates without lines; **open**) |
| 14 | [Tactic tags on losing lines, cook-port bugs](#14-tactic-tags-on-losing-lines-and-cook-port-bugs) | 2026-09-12 | no (depth index k-1) | both | single machine | 221 | [165](seeds/closed/SEED-165-tactic-tagger-real-game-precision.md) | none | **done** |
| 13 | [Opening eval cache poisoned](#13-opening-eval-cache-poisoned) | 2026-09-09 | suspected | prod | single machine | 220 | [164](seeds/closed/SEED-164-opening-eval-cache-poisoned-legacy-evals.md) | g | **done, residue** |
| 12 | [Benchmark lichess-arm games stamped after one ply](#12-benchmark-lichess-arm-games-stamped-after-one-analysed-ply) | 2026-08-22 | no | benchmark | none | none | none | none (benchmark) | stamp reset **not executed** |
| 11 | [Lichess best moves orphaned](#11-lichess-best-moves-orphaned) | 2026-07-19 | no | prod | server self-heal lanes | quick 260719-fsz | [115](seeds/closed/SEED-115-import-pipeline-backfill-cleanup.md) | a on the lichess-eval lines (since Phase 275) | **done** |
| 10 | [Opening-flaw PVs lost by the lease](#10-opening-flaw-pvs-lost-by-the-lease) | 2026-07-03 | no | prod | none recorded | quick 260703-qgp | [076](seeds/closed/SEED-076-drain-timeout-hole-hardening.md) | b (today) | fixed going forward; repair not recorded |
| 9 | [Local drain re-minted ungated tactic tags](#9-local-drain-re-minted-ungated-tactic-tags) | 2026-07-02 | no | prod | server self-heal (tier 4) | quick 260702-lml | [075](seeds/closed/SEED-075-local-drain-ungated-tactic-tags.md) | none | **done, residue** (~9 rows) |
| 8 | [Pin depth stored as a board index](#8-pin-depth-stored-as-a-board-index) | 2026-06-19 | partly (index) | prod | none recorded | none | [057](seeds/closed/SEED-057-pin-gate-parity-and-depth-index-bug.md) | none | probably healed by later full retags (unverified) |
| 7 | [Opening flaws without a PV](#7-opening-flaws-without-a-pv) | 2026-06-18 | no | prod | backfill + server drain | none | [056](seeds/closed/SEED-056-opening-flaw-pv-gap-engine-games.md) | i | **done** |
| 6 | [`lichess_evals_at` never stamped at import](#6-lichess_evals_at-never-stamped-at-import) | 2026-06-16 | no | prod | none | quick 260616-pjh | none | o (new imports, since Phase 275) | fixed going forward; backfill **not run** |
| 5 | [Eval holes stamped complete](#5-eval-holes-stamped-complete) | 2026-06-14 onward | partly | prod | single machine + server drain + fleet | quick 260703-nux, 260725-da3, 260805-m73 | [045](seeds/closed/SEED-045-bounded-retry-full-eval-drain-holes.md), [076](seeds/closed/SEED-076-drain-timeout-hole-hardening.md), [139](seeds/closed/SEED-139-eval-hole-prevention.md) | e + daily resweep | **done** |
| 4 | [Analysed lichess games got no flaw PVs](#4-analysed-lichess-games-got-no-flaw-pvs) | 2026-06-13 | no | prod | backfill | (D-117-13) | [043](seeds/closed/SEED-043-lichess-best-move-pv-backfill.md) | i (lichess-eval lines) | **done** |
| 3 | [Flaw eval off-by-one on engine games](#3-flaw-eval-off-by-one-on-engine-games) | 2026-06-13 | **yes** | prod | migration wipe + server drain | 117.1, 117.2 | [044](seeds/closed/SEED-044-flaw-eval-offbyone-engine-games.md) | j.1, j.3 (since 2026-12-04), k (since Phase 275) | **done** |
| 2 | [Chess.com archive months silently skipped](#2-chesscom-archive-months-silently-skipped) | 2026-04-25, 2026-08-06 | no | prod | none | quick 260806-p9n | none | none (h checks fields, not missing games) | **not repaired** |
| 1 | [Smaller import defects](#1-smaller-import-defects) | 2026-03 to 2026-09 | no | prod | migrations / none | various | none | h (partly) | mixed, see entry |

Known wrong data that has **no repair planned yet**: [entry-eval readers one move late](#known-gaps-without-a-repair)
(SEED-261202-e4n, one-ply), 2,037 old missed lines stored as `[]`, 1,229 June games with mismatched count columns,
last-move flaws of lichess-eval games without a refutation line (#23, SEED-261205-t3l).

## The one-ply pattern

Seven entries trace back to the two storage conventions of `game_positions.eval_cp`: a full-pass row Q holds the
eval of position Q+1 (post-move), an entry-pass row holds the eval of its own position (no-shift). Readers and
writers that assumed the other convention caused #20 (defect 2, with its unrepaired remainder #28), #19, #3, partly #15 and #5 (SEED-049 false holes),
possibly #13, and the unrepaired entry-reader gap (SEED-261202-e4n). The off-by-one also hit two research
samplers (SEED-145, SEED-153 ledgers; no stored data). Guards in place now:

- the ground-truth pipeline test of Phase 271 (D-17): a fake engine answers per FEN, every row is checked against
  the position it is supposed to describe, with the convention in one helper;
- canaries j.1 (even/odd row eval gap; a shift swaps or flattens it) and j.3 (last eval agrees with the result);
- the fresh-engine check with a control group in repair scripts (Phase 271 D-19).

Still missing: one accessor for "eval of position Q" that every reader uses (SEED-261202-e4n).

## Incidents

### 35. Black-to-move starts stored with swapped colors

- **Seed / phase:** [n9t](seeds/SEED-261108-n9t-practice-position-vs-bot.md) (D5), Phase 293 (D-08).
- **Discovered:** 2027-01-02, in the explore session on playing a bot from any position.
- **Gap:** in a game whose start position has Black to move, every ply belongs to the wrong color. The mistakes of
  both players are mostly missing, and whatever reads the mover from the ply (flaw side, clocks, the filters for
  your own moves) has it reversed. Moves and positions are right. Accuracy, ACPL and the eval chart were not checked.
- **Size:** prod 2027-01-02: 592 games of 31 users, all chess.com, 558 with a full analysis. Of the 438 with at least
  20 plies, 22 (5%) have a flaw row; of the White-to-move custom starts of that length it is 802 of 868 (92%). The 592
  games hold 30 flaw rows in total, which are suspect.
- **Cause:** not one-ply-off. `process_game_pgn` (`app/services/zobrist.py`) numbers plies from 0 whatever the side to
  move, while all readers take an even ply as White's move (`is_opponent_expr`, `mover_color_expr`,
  `mover_color_for_ply`, the move walk in `flaws_service`). With the colors swapped, a drop in the eval reads as a gain.
- **Prevention:** a pipeline test with a Black-to-move start when custom starts were added (Phase 210).
- **DBs:** prod. Benchmark and dev not checked.
- **Fix:** released 2027-01-02 (#612): the first move of a Black-to-move game gets ply 1, so an even ply is
  White's everywhere (Phase 293, D-18). `tests/test_black_to_move_pipeline.py` plays one game and its mirror image
  through the import and the analysis.
- **Repair:** `scripts/repair_black_start_plies.py`, to run right after the release that carries the fix. It rebuilds
  the rows from the stored PGN, clears the analysis and queues the games again. Dry run on prod 2027-01-02: 561 games
  (27,390 rows, 30 flaws, 9 best-move rows), all match their PGN, none left alone, 533 go to the queue. The other 31 of
  the 592 have no moves, so nothing is stored for them.
- **Canary:** h (`ply_gaps`) expects the first ply from the start position, so a game still numbered from 0 warns. It
  reads recent imports only; AC-4 of the phase checks the repaired games.
- **State: done** for prod, 2027-01-02. 561 games repaired after the release (5 first, then 556; none skipped), the 533
  with a queue job analysed again by 15:42 UTC (57 minutes). No game has a row 0 any more. Of the analysed
  Black-to-move games with at least 20 plies, 414 of 427 (97%) have a flaw; White-to-move starts 802 of 856 (94%).
  2,244 flaw rows instead of 30, and the blunder counts on `games` match them. The 28 guest games are renumbered only.
  Benchmark and dev are still not checked.

### 34. Facepalm scores not re-done after two repairs

- **Seed / phase:** follow-up of [#20](#20-lease-skips-lost-flaw-lines-and-entry-ply-flaws) (Phase 271) and
  [#26](#26-flaw-rows-of-an-earlier-analysis-left-on-june-2026-games).
- **Discovered:** counted 2026-12-06 while closing #26 (211,808 games), left as a backlog; measured 2026-12-26 on
  an owner question.
- **Gap:** a re-classification clears a game's Maia and facepalm stamps, and the affected games were not
  re-scored afterwards. Moves the repair upgraded to a blunder had no facepalm score, moves it downgraded to a
  mistake kept their old blunder values. All other values were still right.
- **Size:** prod, 228,853 games without the stamp (1,253 analysed in June, 227,600 later, all but 8 of those in the
  window of #20). In them 1,186 of 862,563 blunders lacked a score they could have (591 by the user, 595 by the
  opponent, 989 games) and 551 mistakes in 443 games kept blunder values. One stored score was off (by 0.006).
  Benchmark, 35,544 of 740,452 analysed games with flaws: 7,791 of 137,539 blunders lacked a score they could have
  (4,251 games) and 1 mistake kept blunder values. Most had no line facts and no best-reply value. The number is
  close to the 7,986 lines #20 handed to tier 4 there; that they are the same blunders was not checked.
- **Cause:** Phase 271 D-04 says "the Maia backfill re-scores on its own". It does not: `backfill_maia_flaws.py`
  is an operator script. `repair_lease_skips.py` prints no reminder for it, `backfill_flaws.py` does.
  **Not one-ply.**
- **Prevention:** a repair that re-classifies flaws ends with a `backfill_maia_flaws.py` run, as a step of its
  plan; `--status` shows the games that wait.
- **DBs:** both.
- **Fix:** `scripts/backfill_maia_flaws.py --db prod --workers 12` (full mode), released code, from ai-slim: pilot
  of 499 games 2026-12-26, full run 22:35 to 06:17 UTC (7 h 43 min, about 52 flaws a second), no failed write.
  Then the same with `--db benchmark`: 2026-12-27 08:59 to 10:25 UTC, no failed write.
- **Check:** every value of the 1,461,308 prod and 234,853 benchmark flaws compared with a copy taken before the
  run: no score lost, and apart from the one score above no existing value of a blunder changed. Copies, logs and
  compare script: `temp/maia-rescore/` on ai-slim.
- **Canary:** none.
- **State: done** 2026-12-27, 0 games without the stamp on both. Still without a score by design or for lack of
  data: 2,833 blunders in the prod games, nearly all by opponents without a rating, and 31 in the benchmark games.

### 33. Insufficient-material claims stored as unknown

- **Seed / phase:** none, direct fix on `main` with the end-of-game badges.
- **Discovered:** 2026-12-23, while reading the stored endings for those badges.
- **Gap:** `games.termination` is `unknown` instead of `draw` for lichess games with status
  `insufficientMaterialClaim`. The result (`1/2-1/2`) and `termination_raw` are correct.
- **Size:** prod 2026-12-23: 58 games, all drawn. Dev: 2.
- **Cause:** not one-ply-off. The status was missing from `_LICHESS_STATUS_MAP`, and an unmapped status falls back
  to `unknown` without a report.
- **Prevention:** a Sentry message for an unmapped lichess status, as chess.com's unknown results have.
- **DBs:** prod and dev. Benchmark not checked.
- **Fix:** the status maps to `draw` (`app/services/normalization.py`), for games imported after the deploy
  (2026-12-23, #579).
- **Repair:** 2026-12-23 06:39 UTC, after the deploy, in one transaction on prod (58 rows, all drawn), then on dev (2 rows):
  `UPDATE games SET termination = 'draw' WHERE termination_raw = 'insufficientMaterialClaim' AND termination = 'unknown';`
  Effect of the gap: the game card showed no ending text. The ½ badges read the result and were right without it.
- **Canary:** none.
- **State: done** on prod and dev. Benchmark not checked.

### 32. Flaw lines of a fat game written off

- **Seed / phase:** [SEED-073](seeds/closed/SEED-073-fat-game-flaw-blob-lease-500.md) (2026-07-01) chose this on purpose.
- **Discovered:** 2026-12-16, morning health check: canary i (lichess-eval) warned on 78 empty missed lines and 82 empty
  allowed lines of 7,363. 78 of each are game 2781214; the other 4 allowed lines are last moves into a drawn final
  position, where `[]` is correct.
- **Gap:** a game whose flaw lines need more than 1,024 positions (`MAX_SUBMIT_EVALS`, about 74 flaws) got `[]` on every
  line. `[]` counts as done, so its flaws have no line blobs and no tactic tags for good.
- **Size:** prod 2026-12-16: 1 game (2781214, 78 flaws, 0 tags), the only one with 20 or more flaws and both lines
  `[]` on them. Its position rows hold the pvs, so nothing has to be searched again at node 0.
- **Cause:** not one-ply-off. SEED-073 took the write-off over a lease in parts because such a game kept the tags of
  its first classification. That stopped being true when new flaws began to get their tags from tier 4
  (`blobs_pending`), and nobody looked at the decision again. The repair of #31 made the game analysable on 2026-12-15.
- **Prevention:** a test or note that tied the write-off to its premise (the tags exist already).
- **DBs:** prod. Benchmark not checked.
- **Fix:** `eval_apply.flaw_blob_lease_part` (deployed 2026-12-16, #556): such a game is leased in parts, whole flaws
  per request, on both lanes; flaws not in the submit stay NULL and pending.
- **Repair:** 2026-12-16 04:55 UTC, after the deploy (the old code would have written `[]` again), in one transaction
  on prod:
  `UPDATE game_flaws SET missed_pv_lines = NULL, allowed_pv_lines = NULL WHERE user_id = 1121 AND game_id = 2781214;`
  `UPDATE games SET blobs_completed_at = NULL WHERE id = 2781214;`
  Tier 4 rebuilt the lines in two draws once the new imports ahead of it were done: 74 flaws by 07:50 UTC, the last 4
  and the blob stamp at 08:08 UTC. Afterwards all 78 flaws have a missed and an allowed line, none is `[]`, and the
  game has 1 missed and 5 allowed tactic tags.
- **Canary:** i saw it only because the day had few lichess-eval flaws (1.06% against a 1% threshold).
- **State: fixed and repaired.**

### 31. Long lichess-eval games without evals past ply 200

- **Seed / phase:** [t2h](seeds/closed/SEED-261210-t2h-lichess-eval-tail-past-ply-200.md). No phase yet.
- **Discovered:** 2026-12-10, morning health check: canary k (lichess-eval) warned on 16 of 9,499 flaws, all in
  game 3475939 (lichess classical, 266 plies, imported 2026-12-09).
- **Gap:** lichess's server analysis stops after 200 plies, so the PGN of a longer game has no `%eval` from
  ply 200 on. A game with `lichess_evals_at` set never gets evals from our full pass (it fills PVs and best moves
  only), so those rows stay empty. When fewer than 90% of the movable rows have an eval (`EVAL_COVERAGE_MIN`),
  `classify_game_flaws` returns `GameNotAnalyzed` and the game has no flaw rows at all, while its count columns
  hold lichess's own counts from the import (`normalization.py`, the `analysis` field). Above 90% the flaw rows
  stop at ply 199 and the tail is never classified.
- **Size:** prod 2026-12-10, non-guest lichess-eval games with the full-eval stamp and more than 201 plies: 178
  games, **32 with empty rows from ply 200 on** (31 start at ply 200, 1 at ply 300: game 2877749). **12 have no
  flaw rows** (coverage 0.71 to 0.89, all with the count columns filled); 20 have flaw rows only before the gap. Imported
  2026-04-11 to 2026-12-09, so new cases keep coming. Benchmark: 0 of 1,098 long lichess-eval games (rows hold
  our engine's evals).
  Query: lichess-eval games with `ply_count > 201` whose rows below `ply_count - 1` have no eval from ply 200 on.
- **Cause:** not one-ply-off. The pipeline assumes a lichess-eval game is analysed by lichess end to end;
  lichess's analysis has a ply limit.
- **Prevention:** a coverage check at the point a game is marked as a lichess-eval game (or at the full-eval
  stamp) would have shown it. The full-eval stamp is set on a game the classifier calls not analysed.
- **DBs:** prod.
- **Not only long games (2026-12-15):** lichess can also stop a few moves before the end of a short game. Four games of
  9-13 plies (2361825, 2701033, 3234427, 3234616) had no flaw rows for this reason, and 2157466 lacks two rows.
- **Fix:** `eval_apply._lichess_gap_eval` (deployed 2026-12-15, #555). Both lanes already searched every position of
  these games and dropped the evals; a row lichess left empty now gets our post-move eval, lichess's evals stay. A row
  that stays empty counts as a hole. Games analysed by prod before the deploy still get the gap.
- **Repair:** `scripts/repair_lichess_eval_gaps.py --db prod`, 2026-12-15 15:18 UTC, the 15 games without flaw rows (11
  long, 4 short): 486 evals and 265 flaw rows added, counts taken from the classified rows, 0 errors. Afterwards 0
  lichess games had counts that differ from their flaw rows. Tier 4 built the lines within minutes, except for game
  2781214 (78 flaws, over the 1,024-position cap, `[]` on every line until its repair: #32).
- **Second repair:** 2026-12-19, the 22 non-guest games with a partial gap: all written, 0 errors, 16 flaw rows added,
  counts equal the flaw rows in all 22. The one row still empty is a draw by bare kings (3427777). The lines of the new
  flaws are left to tier 4.
- **Left open:** the guest games, and 13 games the script also lists whose only empty row is the last move (short
  resignations and draws; a drawn final position is empty by right). Not looked into.
- **Before the second repair:** 22 non-guest games with flaw rows before the gap and none after it (21 long, 1 short), and 2 guest
  games. Same script without `--game-id`; `--list` names the non-guest ones. Run it after the deploy, so new cases are included.
  Re-checked 2026-12-19 (games over 201 plies only): 21 non-guest and 1 guest game still have the gap, all stamped
  before the deploy, so the fix holds and the script can run.
- **Canary:** k (lichess-eval line) sees only the no-flaw-rows case, and only for a game completed in the
  window or drawn by the one-in-500 older sample. The 20 games with a partial tail are invisible (a row without
  an eval implies no flaw).
- **State: fixed and repaired,** residue see Left open.

### 30. Lichess-eval rows the entry pass filled with a duplicate

- **Seed / phase:** [e4n](seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md) D4, Phase 281 D-04 and AC-11.
- **Discovered:** 2026-12-09 (count), during Phase 281.
- **Gap:** when lichess left move P (an entry ply) without `%eval`, the import-time entry pass tested row P, found
  it empty and wrote the eval of position P there. Row P-1 already holds lichess's eval of position P, so row P is a
  duplicate one move behind, and the eval of position P+1 is missing. The flaw on move P reads a drop of about 0;
  the flaw on move P+1 is graded from position P. In lichess-eval games the full pass writes best moves only, never
  an eval, so nothing ever corrected the row.
- **Size:** prod, random 10,000 of 117,639 lichess-eval games, PGN parsed: **81 games (0.81%), 81 rows**; 75 with
  row P-1 filled (duplicate: clear), 6 with row P-1 empty too (the value belongs on P-1: shift); 44 on the game's
  last move (no flaw impact); 12 on a counted entry (5 middlegame, 7 endgame span). Prod-wide about 950 games.
  Same sample: 30 more rows in about 9 games hold an eval that is not in the PGN and are not entry rows; cause not
  checked (not this gap). Script: `temp/281-strict-entry-eval/ac11_lichess_entry_filled.py`.
- **Cause:** **one-ply-off**: the entry pass's presence check tested row P (its own no-shift convention) instead of
  row P-1, where a post-move source stores the eval of position P.
- **Prevention:** one stored convention and one accessor (what Phase 281 does); a presence check should ask the
  same row the readers read.
- **DBs:** both. Benchmark dry run 2026-12-10: 29,730 games (of 641,855 lichess-eval; a sample of 400 had every
  write on the last rows, mostly an eval on the final-position row). 90,872 benchmark lichess games hold our
  engine's evals (homogenization) and are left alone.
- **Fix:** Phase 281 move script, D-16: per row from the PGN, a duplicate is cleared, a value whose row P-1 is
  empty moves there. Flaws classified from the old value are not reclassified (deferred, Phase 281 SUMMARY).
- **Canary:** none planned; finding the rows needs the PGN.
- **State: done, residue.** Residue: the flaws of the rewritten games were classified from the old values and are
  not reclassified (prod 965 games, about 360 with the change before the last move; benchmark 29,730), see
  SEED-261210-r5f. Dev done 2026-12-10 (116 games; 2 ambiguous games cleared on the 15:16 UTC re-run). Benchmark
  done 2026-12-10: 29,730 games fixed, second run 0 rows (46 adjacent-entry games skipped as ambiguous, by design).
  Prod done 2026-12-10 after the deploy (new code live 15:52:23 UTC, `--old-code-until 2026-12-10T15:53:00+00:00`):
  950 fixed (2 re-queued), 14 ambiguous games the old code wrote cleared and re-queued, 1 mixed cleared, 4 not
  matching the PGN left alone, 145 stray rows left alone. Second run: 0 lichess rows written (2 ambiguous games
  re-stamped by the new code skipped). Flaws classified from the old values are not reclassified
  (SEED-261210-r5f; game list `temp/entry-eval-move/d16-lichess-games-prod.txt`).

### 29. Entry readers one move late (two stored eval conventions)

- **Seed / phase:** [e4n](seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md), Phase 281.
- **Discovered:** 2026-12-02 (measured in the review of SEED-261202-k8r, its D6), registered 2026-12-09.
- **Gap:** every writer stores the eval of position P on row P-1 (post-move) except the import-time entry pass,
  which stores it on row P. The endgame-entry and middlegame-entry readers read row P, so in fully analysed and
  lichess-eval games (about 97% of prod) they judge the user one move after the phase began. The benchmark is about
  64% entry-only, so prod user numbers are compared against zones built mostly on the other convention.
- **Size:** prod, 6,000 recent engine games: the conversion/parity/recovery bucket differs between position P and
  P+1 in 7.7% of 1,655 spans against a 1.9% noise floor, so about 6% of endgame spans are filed in the wrong
  bucket. Stored rows in the old layout: prod about 31,736 entry-only games (transient, the full pass rewrites
  them), benchmark about 1.78M entry-only games.
- **Cause:** **one-ply-off**. SEED-044 (June 2026) moved the full pass to post-move storage and left the entry pass
  no-shift; the readers kept reading the entry row.
- **Prevention:** one stored convention and one accessor for "eval of position Q" (the one-ply pattern above).
- **DBs:** both (readers on both; old-layout rows on both).
- **Fix:** Phase 281: writer, presence checks and readers switch together; a move script shifts the entry-only
  rows on prod, benchmark and dev; benchmark zones regenerated.
- **Canary:** s (Phase 281): engine games without the full-eval stamp whose middlegame-entry eval sits on the
  entry row. Prod before the move: 31,937 of 32,417.
- **State: done.** Dev done 2026-12-10 (143,406 shifted; after :8000 ran the new code, a re-run cleared the 1,916
  half-finished games the old code had refilled, and the second run wrote 0; canary s 0 of 148,033). Benchmark
  done 2026-12-10: 1,791,151 shifted, 7 half-finished cleared and refilled by the lane; second run 0 rows. Prod
  done 2026-12-10 after the deploy (16:01 to 16:42 UTC): 32,191 shifted, 33,156 games and 129,638 rows written,
  0 changed under the lock. Second run: 0 old-layout rows; it re-queued 4 games imported at 16:47 that the full
  pass was in the middle of (D-05 cannot tell them from the old layout; their entry rows were refilled in the new
  layout within seconds). Canary s on prod: 0 of 32,644. Percentiles recomputed for 741 users the same day.

### 28. Lease skips the #20 repair could not see

- **Seed / phase:** [Phase 271](phases/271-lease-skip-fix-and-repair/SUMMARY.md) (found and repaired as its follow-up).
- **Discovered:** 2026-12-08, following up game 3124957 from #27: a mate-in-1 tag at ply 17 on row 16 (the
  middlegame entry), which holds -173 cp. Stockfish 18 (depth 16): position 16 is -176, position 17 is mate in 1.
- **Gap:** #20 defect 2 left in place on games the #20 repair never selected: row E (a middlegame or endgame-span
  entry) still holds the entry pass's no-shift eval of position E, not the eval of position E+1, because position
  E+1 was never searched. The eval graph is flat across move E, the flaw on move E+1 is graded against the wrong
  "before" eval, and the flaw of move E itself is missing (its swing is booked on E+1). Examples: 2466307 (move
  16 drops +87 to -63, no flaw at 16), 2366657 (the flaw at 16 loses 240, graded as 124).
- **Size:** a 1-in-50 slice (`id % 50 = 7`) of engine games completed 2026-07-03 to 2026-12-02 23:56: 643 entry
  rows whose next move is a flaw with E+1 <= 20, 222 of them with row E within 15 cp of row E-1. Stockfish 18 at
  depth 16 on both positions (221 replayed): **27 stale**, 1 marginal "correct" (within engine noise), 193 where
  move E changed the eval by less than 60 cp, so the two cannot be told apart. About **1,350 games** prod-wide with
  a wrong eval of 60 cp or more (Poisson range about 900 to 2,000), at most about 11,000 rows counting the quiet
  ones. Past ply 20: 2 stale, 2 "correct" in a random 80 of 710 such rows, all four 60-70 cp swings in decided
  positions, i.e. noise: no sign of the gap there. **Backlog only:** games analysed since the #20 forward fix
  (completed after 2026-12-03 06:00) show 0 stale in a random 120 of the same selector, and the share of such
  rows with row E within 15 cp of row E-1 is 25.2% (144 of 572) against 34.5% before the fix; the 252 D-02 fill
  lived only in `scripts/repair_short_lines.py`, not in `app/`.
- **Cause:** **one-ply-off** (the #20 defect 2 eval), left behind by two repairs that did not know of each other.
  The #20 repair finds a skipped position only by `best_move IS NULL` on its row (D-11). Phase 252 ran in November,
  before #20 was known, and D-02 gave every NULL best move on a line's node-0 row the line's first move, without
  touching any eval. On a skipped E+1 whose flaw line was a `[]` sentinel within ply 20 (252 selector B), that
  erased the only marker: row E+1 got a best move and a pv, row E kept the stale eval. Supported, not proven: all
  27 stale rows sit at E+1 <= 20 with a flaw at E+1 whose best move is its pv head, and the gap stops at ply 20
  like selector B; 252 kept no per-row log that would confirm it.
- **Prevention:** a marker that says what a row is missing, not one inferred from a column another job may fill.
  Concretely: the #20 census should have checked "eval of position E+1 present on row E" against an engine sample
  (the D-19 fresh-engine check compared control games, not entry rows ahead of a flaw).
- **DBs:** both. Benchmark: 1,461 games selected by the census on 2026-12-09 (252 and its D-02 ran there too).
- **Fix:** `scripts/repair_lease_skips.py --selector residue` (owner approved 2026-12-08). It selects position
  E+1 when row E is an entry, E+1 <= 20, row E+1 is a played flaw and row E is within 15 cp of row E-1, in games
  completed 2026-07-03 up to the #20 forward fix (2026-12-02 23:56 UTC). It writes the fresh eval only when it
  differs from the stored one by 30 cp or more (or a mate is involved), so the quiet rows keep their eval and their
  flaws; the stored best move is kept and a pv is written only if it starts with that move. Re-classifies flaws and
  gives new flaws their lines like the #20 run. Not covered: a stale row E whose neighbour is a mate (rare).
- **Canary:** none can see it without an engine. Canary c (entry-move flaw rate) is too coarse for ~1,350 games.
- **State: prod repaired 2026-12-08** (pilot plus full run, 07:12 to 09:08 UTC, 6 engines, all gates PASS).
  10,964 positions searched or taken from the opening cache (census: 11,058), **2,370 evals fixed**, 8,596 left
  as within noise; 610 flaws added, 37 removed, 821 regraded, 2,368 games re-classified. D-19 check: 300 of the
  2,370 repaired rows re-searched, median 7 cp from the position after the move and 67.5 cp from the row's own
  position; 2,000 control games unchanged. Reports: `reports/lease-repair/*-prod-all-residue-*.md`.
  **Benchmark lane repaired 2026-12-09** (owner, at the Phase 271 close; pilot plus full run, 8 engines, about 15
  min, all gates PASS): 1,461 games, 1,457 searches and 4 cache answers, **453 evals fixed**, 1,008 left as within
  noise (the census still counts exactly these 1,008 afterwards, by design); 128 flaws added, 3 removed, 160
  regraded, 0 drill rows orphaned. D-19 check: 300 rows, median 7 cp from the position after the move, 61.5 cp
  closer to it than to the row's own; 0 of 2,000 control games changed. Count columns match `game_flaws` on all
  211,594 lane engine games. Reports: `reports/lease-repair/*-benchmark-lane-residue-20261209T*.md`.
  **Retagged 2026-12-09** (owner, after the close), scoped with the new `retag_flaws.py --game-ids-file`. Prod:
  the 2,370 games of the residue run's repaired-rows log, 21,634 flaws, **2 tags changed**
  (`reports/retag/retag-2026-12-09-prod-28.md`). Benchmark: that log was lost with the close worktree, so the
  residue selector without its eval and flaw conditions (68,522 games, 504,009 flaws, a superset of the 1,461),
  dry run **0 would change**, nothing to write (`reports/retag/retag-2026-12-09-benchmark-28.md`). The tags
  depend on the stored lines, which the run did not touch on regraded flaws; added flaws are tagged when tier 4
  gives them lines. Scan scripts and results: `temp/data-gaps-28/` (gitignored, on ai-slim).

### 27. Mate lines on a centipawn eval in June-2026 games

- **Seed / phase:** none.
- **Discovered:** 2026-12-08, morning health check: "older engine | l missed mate tags without the mate score or
  the depth it gives | 1 | 396 | WARN" (game 946841, ply 36).
- **Gap:** the stored line of a flaw position ends in a forced mate and the flaw carries a correct missed-mate tag,
  but the stored eval of that position is a centipawn score. Game 946841, ply 36 (19.Qxf6): row 35 holds +972 cp
  and best move Qa6; the line on row 36 is 19.Qe6 ... mate (11 plies), and Stockfish 18 at depth 26 gives mate in
  6 with Qe6. The tag (depth 10 = 2 x 6 - 2) is right; the eval and best move are stale. The flaw's severity is
  the same either way (blunder), so the flaw list is unaffected; the eval shown on the board is wrong.
- **Size:** in a 1-in-50 slice of analysed engine games (2026-12-08), 3 of 3,833 missed-mate tags sit on a
  centipawn eval (0.08%, about 150 prod-wide by extrapolation). Two are this June class (946841 is a fourth, from
  the canary's slice): games completed 2026-06-16/17, a mate in 6 (depth 10, 11-ply line) on an eval of 900 to
  1,300 cp. Allowed-mate tags: 0 in the canary's older slices of 2026-12-07 and 2026-12-08.
- **Cause:** not established. In two of the three June games the line's first move differs from the stored best
  move, so the line came from a later search than the eval (the June re-analyses of #3 and #5, or the line repair
  of #18, are candidates). **Not one-ply** for the June class.
- **Second case, different cause:** game 3124957 (completed 2026-10-22), ply 17: a mate-in-1 tag (9...Qxf2#) on
  row 16, which holds -173 cp. Confirmed 2026-12-08 as a #20 defect 2 eval the #20 repair could not see: **#28**.
- **Prevention:** one write that stores eval, best move and line of a position together, from one search.
- **DBs:** prod. Benchmark not checked.
- **Fix:** none. The canary's older-sample `l` lines judge against
  `CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT=1` (was 0), so this residue no longer warns every few mornings; the
  day's games keep zero tolerance.
- **Canary:** l, "older engine" lines.
- **State: not repaired.** The October case (3124957) is #28, repaired 2026-12-08 (row 16 now holds mate in 1).

### 26. Flaw rows of an earlier analysis left on June-2026 games

- **Seed / phase:** none. Direct fix (branch `fix/stale-flaws-rederive`). Merges the two "Known gaps without a
  repair" bullets about June-2026 games (count columns against `game_flaws`, flaw rows against stored evals).
- **Discovered:** 2026-09-27 as 1,229 games with count mismatches (`reports/db-stats/db-report-prod-2026-09-27.md`);
  2026-12-06 as flaw rows that do not follow from the evals, by the "older engine" lines of canary k (Phase 275).
  Read as one population on 2026-12-06: in a sample of 2,750 June engine games, 21 had such rows, and in all 21
  the count columns matched the stored evals and not the flaw rows.
- **Gap:** `game_flaws` rows of an earlier analysis on games whose evals were rewritten afterwards: rows the
  stored evals do not imply, rows with the old severity, a few implied flaws without a row. Evals, count columns
  and accuracy agreed with each other; only the flaw rows were behind, so the flaw list, flaw filters and flaw
  statistics showed mistakes and blunders that the game's evals do not support.
- **Size:** prod, 1,258 games of 59 users among the 287,341 analysed games stamped in June 2026 (0.44%): 2,180 rows
  the evals do not imply, 1,039 rows with another severity, 22 implied flaws without a row. One drill item sat on
  a row that was deleted. Other months were not scanned: the daily canary sample showed June games only.
- **Cause:** not replayed. The evidence fits one path: until 2026-07-04 (#243, the diff/upsert of Phase 150) a
  re-analysis inserted flaws with `ON CONFLICT DO NOTHING` and never deleted or updated the rows of the analysis
  before, and June evals were rewritten twice (the re-analysis after #3, the hole refills of #5). **Not
  one-ply.**
- **Prevention:** a write path that replaces derived rows whenever their source rows change (the diff/upsert),
  from the first re-analysis on; a check of flaw rows against evals (canary k) before the first eval rewrite.
- **DBs:** prod. Benchmark not checked.
- **Fix:** `scripts/backfill_flaws.py --db prod --stale-flaws --completed-from 2026-06-01 --completed-to
  2026-07-01`: a scan with the classifier's own per-move pass, then `_classify_and_fill_oracle` (the
  blob-preserving diff/upsert) per stale game. Single machine (ai-slim), 2026-12-06 12:07 to 12:30 UTC, 22
  minutes, after a dry run of 17.5 minutes with the same counts. 1,258 games re-derived, 0 errors; a re-scan of
  the 1,258 games found 0 stale. Logs: `temp/stale-flaws/` on ai-slim.
- **Canary:** k, the "older engine" and "older lichess-eval" lines (one game in 500 a day).
- **State: done, residue.**
  1. The 22 inserted flaws (9 games: 468856, 753181, 974029, 974077, 993485, 1309619, 1342406, 1428772, 1541803,
     all on plies 1 to 15) have no line: their rows hold no pv, so tier 4 wrote the `[]` sentinel on both lines
     within seconds (21 of 22 on 2026-12-06, the last still NULL). They need a search, for example a re-analysis
     of the 9 games. No daily canary reads them (b and i read the games of the last 24 h).
  2. The re-derive cleared the Maia and facepalm stamps of 1,249 games. Re-scored 2026-12-27 together with the
     backlog of the #20 repair (211,808 analysed games with flaws had no Maia stamp on prod on 2026-12-06), see
     [#34](#34-facepalm-scores-not-re-done-after-two-repairs).

### 25. Analysis data on games from an impossible start position

- **Seed / phase:** none. Direct fix on `main` (branch `fix/resweep-skip-invalid-root`), follow-up of quick
  260914-w1m (FLAWCHESS-BE).
- **Discovered:** 2026-12-06 by the morning health check: canaries e (`66 | 134237`), f (1 count mismatch, 2
  games with NULL counts) and b (`2 | 41484`) warned, all three on the same 5 games. The stored data is older:
  it dates from before the engine guard of 2026-09-14 and was left in place then ("a separate decision").
- **Gap:** two things on chess.com custom-position games whose start position fails `Board.is_valid()` (16
  pawns on one side, pawns on the back rank, 24 knights a side):
  1. **wrong data:** evals, best moves, lines, flaws, counts, accuracy and ACPL that Stockfish produced on these
     boards before the guard. The numbers mean nothing, and the flaws sit in `game_flaws` like any other flaw;
  2. **a stamp loop, no data loss:** since the guard such a game is stamped complete with NULL evals. The daily
     resweep (`resweep_holed_games`) read those as holes and re-armed the game each time it ran, the drain
     stamped it again within the hour, and the fresh stamp put it into the 24 h canary window.
- **Size:** prod 14 games of 4 users (10, 11, 397, 1179) on 4 start positions, census 2026-12-06 (the 1,577
  `[SetUp "1"]` games have about 190 distinct start positions; the 84 with an unusual piece set, an en-passant
  square or reduced castling rights were checked with python-chess, the rest are ordinary opening positions). 12 of them hold data:
  559 position rows with an eval, best move or line, 47 flaws, 54 `game_best_moves` rows. No drill items and no
  Blunder Check windows point at them. 5 of the 14 had NULL evals and were in the loop.
- **Cause:** the guard of 2026-09-14 was forward-only, and the resweep's hole predicate is SQL, which cannot
  tell "never searched on purpose" from "search failed". Its docstring accepted re-arming unevaluable games on
  the evidence that a prod dry run returned 0 candidates; the guard made that false and nothing re-measured it.
  **Not one-ply.**
- **Prevention:** a resweep test against the no-targets path when the guard was added; cleaning the 12 games
  in the same change instead of deferring it without a register entry.
- **DBs:** prod. Benchmark not checked.
- **Fix:** forward: `resweep_holed_games` drops candidates whose PGN has no game or an impossible start position
  (`has_unanalyzable_root`, `_drop_unanalyzable_games`). Backlog: a one-transaction cleanup of the 14 games
  (delete the flaws and best-move rows, NULL the evals, best moves, lines, counts, accuracy and ACPL; stamps
  stay), written as `temp/impossible-root-cleanup/cleanup.sql` on ai-slim (run 2026-12-06, see State). Prod dry run of the resweep
  on 2026-12-06: 5 games before the fix, 0 after. It must run after the
  forward fix is deployed: without it the resweep re-arms all 14 games.
- **Canary:** e and f (and b while flaws exist) on the day such a game is stamped. A newly imported game of
  this kind still trips e and f once, on its first stamp; a WARN made up of `[SetUp "1"]` games without any
  eval is this known state, not a new gap.
- **State: closed.** Forward fix deployed in #542 on 2026-12-06. Cleanup run on prod the same day, after the
  deploy: 47 `game_flaws` rows and 54 `game_best_moves` rows deleted, 559 `game_positions` rows cleared,
  counts and accuracy cleared on the 14 games. Checked afterwards: no flaw, best-move or eval data left on
  them, all 14 still stamped, resweep dry run on the deployed code re-arms 0 games.

### 24. Tier 4 cannot walk a line that starts at the final row

- **Seed / phase:** found by the independent review of
  [Phase 274](phases/274-lichess-eval-terminal-line/CONTEXT.md) (D-7), while fixing #23.
- **Discovered:** 2026-12-05. The reviewer ran `_replay_board_at_ply('1. e4 e5 2. Qh5 Nc6 *')` and got keys
  0 to 3: the final position is missing.
- **Gap:** the allowed line of a flaw on the game's last move starts at the final row. Tier 4's board map had no
  board there, so it wrote the `[]` sentinel for every NULL such line, whatever pv the final row held: no
  refutation line and no allowed-tactic tag. Engine games and lichess-eval games alike (for lichess-eval games
  #23 usually hid it, as their final row had no pv). Lines blobbed by the worker inside the atomic submit were
  not affected, which is why most last-move flaws are fine.
- **Size:** prod 29,212 last-move `[]` lines with a final-row pv in completed non-guest games (1,106 of them
  lichess-eval), census 2026-12-05; walkability is checked per game by the run. Benchmark 820 `[]` lines with a final-row pv; its 32,630 NULL last-move lines were
  waiting for the same fate and are now fine.
- **Cause:** `_replay_board_at_ply` (`app/services/eval_apply.py`) stored the board before each move only, since
  the tier-4 rollout of Phase 145 (2026-06-30), which matches the June spike in the engine-game count. **Not
  one-ply** in the post-move sense, but an off-by-one in range: plies 0 to N-1 instead of 0 to N.
- **Prevention:** a tier-4 test whose flaw sits on the last move; and not parking an "unexplained" class: the
  first Phase 274 CONTEXT draft deferred these 28,410 lines as a separate look.
- **DBs:** prod and benchmark.
- **Fix:** Phase 274. Forward: the final board is in the map. Backlog: `scripts/repair_terminal_lines.py --pass
  relink` NULLs a `[]` line whose final-row pv walks a legal move (no search); tier 4 rebuilds it. Runs after
  the deploy (a NULLed line would otherwise get `[]` again).
- **Canary:** i ("flaws without a stored line after the flawed move", both eval sources).
- **Repair run 2026-12-05 (prod):** `repair_terminal_lines.py --pass relink` from ai-slim, 32 min: 29,212
  games, 29,210 lines NULLed, 2 skipped (game-over final board with a stored pv), report
  `reports/terminal-line-repair/repair-relink-full-prod-2026-12-05T131506Z.md`. Reading right after: 0 last-move
  `[]` lines with a final-row pv on engine games (28,104 before), 26,906 NULL waiting for tier 4, 33,790 set.
- **Reading 2026-12-09 (prod, completed non-guest games):** last-move flaws 61,716 on engine games and 6,270 on
  lichess-eval games; NULL allowed lines 0 on both, `[]` lines with a final-row pv 0 (engine) and 2 (lichess-eval,
  the two game-over boards the relink skipped). Canary i reads 0 on both eval sources since 2026-12-06.
- **Benchmark reading 2026-12-09:** 856 last-move `[]` lines with a final-row pv (census 820 on 2026-12-05), all
  in armed lane games. The 32,627 NULL last-move lines sit in **unarmed** games: tier 4 on the lane is gated to
  armed games (`BENCHMARK_SELECTION_GATE_ENABLED`), so they belong to the 407,435 unarmed games without lines that
  the lane never walks by design, not to this incident. No §5 metric reads them.
- **Benchmark repair 2026-12-09:** `repair_terminal_lines.py repair --db benchmark --pass relink` from ai-slim
  (:8001 running since 2026-12-07 with #24's fix): 856 games, 856 lines NULLed, 0 unwalkable, report
  `reports/terminal-line-repair/repair-relink-full-benchmark-2026-12-09T214700Z.md`. Tier 4 picks them up
  through the lane's lottery (armed backlog 857 games right after).
- **Benchmark drained 2026-12-09:** the lane's tier 4 (:8001 plus the fallback workers) rebuilt the 857 armed
  games in about 40 minutes. Reading after: on armed lane games, last-move flaws with a final-row pv have 0 NULL
  and 0 `[]` allowed lines (18,430 lines, 5,289 with an allowed tag).
- **State: done.** Fixed going forward (deployed in #541), prod and benchmark repaired.

### 23. Last-move flaws of lichess-eval games have no refutation line

- **Seed / phase:** [SEED-261205-t3l](seeds/closed/SEED-261205-t3l-lichess-eval-terminal-refutation-line.md),
  [Phase 274](phases/274-lichess-eval-terminal-line/CONTEXT.md).
- **Discovered:** 2026-12-05 by the morning health check, canary i on lichess-eval games: `i flaws without a stored
  line after the flawed move | 10 | 1900 | 0.53 | WARN` (threshold 0.5%), with the matching `i allowed-line blob
  empty [] | 10 | 1900`. Present since 2026-06-14, when `include_terminal` arrived (Phase 119/120): about six months
  unnoticed, because no canary read lichess-eval lines before Phase 272.
- **Gap:** a flaw on the game's last move (`f.ply = ply_count - 1`, mostly games that ended by resignation or
  timeout) has no pv on the final row, so its allowed-line blob is `[]`: the refutation cannot be walked and no
  allowed-tactic tag can be set. Example: game 3447658, a blunder allowing mate in 1, then resignation.
- **Size:** prod 5,363 flaws (3,720 blunders) of 289 users. Last 7 days: 199 of 199 last-move flaws on lichess-eval
  games without a line (0.68% of their 29,388 flaws); engine games 10 of 1,733. The 10 flaws of 2026-12-05 are all
  user 1696, one import batch of 2026-12-04. Repair census 2026-12-05 (completed non-guest games, final row without
  a pv): 5,145 games, of them 532 with a game-over final board (525 stalemates, 5 fivefold repetitions, 2
  insufficient material) whose `[]` is correct, so 4,613 need a search.
- **Cause:** `_build_lease_positions` and the submit side (`app/routers/eval_remote.py`, lines 353 and 1305) pass
  `include_terminal=not is_lichess_eval_game`. The reasoning was that lichess evals are never shifted, so no terminal
  eval donor is needed. That holds for the eval, but the terminal search is also the only source of the final row's
  pv, which is the refutation line of a last-move flaw (`_write_flaw_pvs` in `app/services/eval_apply.py` takes the
  line of ply N+1 from that ply's own engine result). **Not one-ply**: the convention is applied correctly, a
  position is simply never searched.
- **Prevention:** a fill-rate canary on lines per eval source from the day lichess-eval games got engine lines
  (SEED-043); the engine-game reading (0.6% of last-move flaws empty) against lichess-eval (100%) would have shown
  it at once.
- **DBs:** prod. Benchmark not affected: its lichess arm runs homogenized (`is_lichess_eval_game` False) and so
  always leased the terminal (772 `[]` of 37,573 last-move flaws, 32,628 NULL waiting for tier 4).
- **Fix:** Phase 274. Forward: the lease, the atomic submit and the local drain search the terminal of lichess-eval
  games for its pv only; a terminal without a pv is a hole. Backlog: `scripts/repair_terminal_lines.py` (a new
  script, not a mode of the running `repair_lease_skips.py`): search the final position, write its pv, NULL the
  `[]` line in the same transaction; tier 4 rebuilds the line and its tags. Prod dry run of 200 games: 98
  searched, 0 failed, 102 game-over. The repair needs #24's fix live: without it tier 4 writes `[]` again.
  Deployed 2026-12-05 in #541. Repair run 2026-12-05 (prod, ai-slim, `--pass search --engines 8`, 13 min): 5,145
  games, 532 game-over, 4,613 searched, 0 failed, 4,613 pvs written and lines NULLed, report
  `reports/terminal-line-repair/repair-search-full-prod-2026-12-05T124302Z.md`. Reading after both passes:
  lichess-eval last-move flaws with `[]` and no final-row pv 532 (all game-over), 3,980 NULL waiting for tier 4,
  1,738 lines already rebuilt.
- **Canary:** i (lichess-eval, "flaws without a stored line after the flawed move" and "allowed-line blob empty
  []"). The 7-day rate (0.68%) sits above the provisional 0.5% threshold, so the line warns on about half the days
  until the fix ships; a WARN made up of last-move flaws is this known gap.
- **State: done.** Reading 2026-12-09: 0 NULL last-move lines on lichess-eval games, 535 `[]` lines, of which 2 have
  a final-row pv (the game-over skips of #24's relink); the rest sit on game-over boards. Canary i (lichess-eval) 0
  since 2026-12-06.

### 22. Duplicate analysis written over a completed game

- **Seed / phase:** found in Phase 271 (`phases/271-lease-skip-fix-and-repair/PLAN.md` section 6); the remaining open
  case is [SEED-261204-d7q](seeds/SEED-261204-d7q-reanalysis-of-completed-games.md).
- **Discovered:** 2026-12-04 by canary b, one day after the lease fix went live.
- **Gap:** a second, late analysis of an already completed game overwrote its evals and flaws; a new flaw whose
  node-0 search had failed got a `[]` line from tier 4.
- **Size:** 1 line among 39,314 since the deploy (game 3445188, ply 20). Before canaries existed this class was
  invisible; its earlier size is not recorded (F-5: an idle fleet leased one game 11 times in 6 s).
- **Cause:** tier-3 picks are not exclusive, and a job-id result was applied over a completed game. **Not one-ply.**
- **Prevention:** exclusive leases, or a "done" check under the per-game lock from the start.
- **DBs:** prod (benchmark not checked).
- **Fix:** `apply_full_eval` discards a result for a game already done (commits 726535b1a, 2de85c0ac), released in
  #540. The damaged line is not in the #20 work list.
- **Canary:** b.
- **State:** fixed going forward, 1 line **not repaired**. Open by design: a job created after completion (stale
  Analyze click) is still applied (SEED-261204-d7q).

### 21. Truncated forced mates got the wrong depth

- **Seed / phase:** none (direct fix, commit `1dcb752ef`; `STATE.md`).
- **Discovered:** 2026-12-03, owner report (game 1457360, ply 56).
- **Gap:** a mate whose 12-ply stored line stops before the mate took its depth from the last stored ply ("mate in
  12" for a mate in 9).
- **Size:** prod 149,380 of 709,074 MATE flaws changed (149,222 depth fixes, 150 suppressions).
- **Cause:** the detector ignored the engine's mate distance. **Not one-ply.**
- **Prevention:** tests at the line-cap boundary.
- **DBs:** prod and benchmark.
- **Fix:** `retag_flaws.py --only-mate`, single machine; report `reports/retag/retag-2026-12-04.md`. Duration not
  recorded.
- **Canary:** l since Phase 275 (a mate tag's depth against the mate score of the position its line starts from;
  0 of 2,009 tags of the day on 2026-12-06). Run by hand on the unrepaired benchmark it reports 11 of 251 tags in a
  1-in-300 sample, all depth 11 on a 12-ply line.
- **State:** prod **done** 2026-12-04. Benchmark **done**: full retag 2026-12-07 19:49 to 21:37 UTC from `main`
  after `1dcb752ef` (5,638,552 flaws examined, 105,329 changed; `temp/lease-repair/retag-2026-12-07-benchmark.md`).

### 20. Lease skips: lost flaw lines and entry-ply flaws

- **Seed / phase:** [SEED-261202-k8r](seeds/closed/SEED-261202-k8r-incremental-lease-skips-lose-lines-and-entry-flaws.md),
  [Phase 271](phases/271-lease-skip-fix-and-repair/CONTEXT.md) (status in `PLAN.md` section 6).
- **Discovered:** 2026-12-02, during the Phase 252 final prod check (about 8.5% empty `[]` line blobs on flaws after
  ply 20). Introduced 2026-07-03 17:48 UTC by SEED-076 (release #239): five months unnoticed.
- **Gap:** two defects from one lease filter (`_lease_position_redundant` skipped a position when the previous row
  already had an eval):
  1. flaw lines stored as permanent `[]` (no pv at node 0), so those flaws can never get a tactic tag;
  2. the position after the middlegame entry and after each endgame-span entry was never searched; the flaw on the
     entry move dropped from 14-15% of games to 0.1%, its swing booked on the next move.
- **Size:** prod: 465,418 of 729,015 engine games since 2026-07-03 (64%), 925,620 skipped positions, 969,022 empty
  lines, about 1.65M searches to repair. Benchmark engine lane: 72,840 of 84,422 games (86%), 144,091 positions,
  10,883 lines, about 164k searches. Extrapolated prod flaw changes: about 144k added, 25k removed, 10k severity.
- **Cause:** defect 2 is **one-ply-off**: the entry pass writes a no-shift eval into row P, the lease read it as the
  post-move eval "position P+1 already searched". Defect 1 is a multi-round pv loss (the final round's result map
  lacks pvs of positions resolved earlier), not a ply error. The submit-side hole test shared the wrong premise.
- **Prevention:** SEED-076's own design text predicted the opposite outcome and nothing measured it. A fill-rate
  check on `best_move` and on `[]` lines would have shown it on day one (2.09% vs 0.1%, >10% vs 0); a ground-truth
  pipeline test with a FEN-keyed fake engine would have failed before merge.
- **DBs:** prod and benchmark engine lane. Lichess-eval and guest games excluded.
- **Fix:** forward fix live 2026-12-02 23:56 UTC (release #536). Backlog: `scripts/repair_lease_skips.py` on a single
  machine (search, re-classify, node-0 pv), `[]` lines handed inline to tier 4 for the fleet to rebuild, then
  retags.
- **Duration:** forward fix in one day. Prod 1% pilot 2026-12-03 (68 min, 7,293 games, all gates and the D-19 check
  pass). Full prod run started 2026-12-04, projected about 4.6 days on ai-slim; relaunched after tunnel drops with
  `bin/supervise_lease_repair.sh` (2026-12-05). The full run moved to the Windows box (28 engines) and reached
  the end of the 729,243-game work list on 2026-12-07 at 05:59 UTC, final segment with every gate PASS
  (`reports/lease-repair/repair-full-prod-all-*.md`; the reports for cursor ranges 7,293-279,693,
  314,493-482,493 and 519,693-632,893 are missing). Census afterwards (2026-12-07, 06:43 UTC): 8 games, 167
  skipped positions, 128 searches left (from 465,418 games and 1.64M searches); 0 open lines without a node-0
  pv. Count columns match `game_flaws` on all 736,111 engine games completed since 2026-07-03.
- **Canary:** a (non-last rows without a best move), b (empty flaw lines without a node-0 pv), c (flaw rate at the
  middlegame entry vs the plies around it), plus e, i and the ground-truth test. Week-later threshold reset due
  about 2026-12-10.
- **State: done for prod and the classical and rapid lane** (Phase 271 closed 2026-12-09). **Open: the blitz and bullet
  lane** (found 2026-12-27). `--scope lane` reads `FULL_ANALYSIS_TRANCHES`, which is classical and rapid only, so 74,494
  blitz and 51,060 bullet games of the window were never in the work list; 92% and 95% of them have an unsearched move and
  none has a flaw on the middlegame entry (1-in-100 sample). They count in the §5 flaw ranges. Planned in
  [SEED-261227-t3b](seeds/SEED-261227-t3b-blitz-bullet-lane-repair-and-ranges.md).
  Prod repair done 2026-12-07. The 8 games the census still counts are all #25 games
  (impossible start position, cleaned on purpose, no evals), so nothing is left that the census can see; about
  1,350 games it cannot see (Phase 252 had filled their marker) are #28 (prod repaired 2026-12-08). D-19 check after the run
  PASS (2,000 control games unchanged). Tier 4 is rebuilding the nulled lines (12,776 NULL lines on prod at 09:40
  UTC, about 1,200 an hour); it writes tags with the blob, so the retag need not wait for it. Benchmark: DB migrated
  to d5f7b9c1e486 and the :8001 backend restarted on `main` 2026-12-07; repair 2026-12-07 09:30 to 19:28 UTC (8
  engines, 72,840 of 84,422 games, 143,798 + 16,787 node-0 searches; flaws 23,053 added, 2,865 removed, 1,357
  severity; 7,986 lines nulled for tier 4), census after it 1 game, repaired by a second pass at 19:37 (census 0);
  check PASS (median 6 cp, 0 of 1,086 control games changed); retag 2026-12-07 (see #21). Reports
  `reports/lease-repair/*-benchmark-lane-20261207T*.md`. Prod retag 2026-12-07 (8,378,932 flaws, 698 changed). Week-later
  canary reading clean, thresholds reset 2026-12-09. Owner spot-check of 11 repaired games passed 2026-12-09.
  Benchmark report regenerated 2026-12-09 after the #28 benchmark run. SEED-261202-e4n is unblocked.

### 19. Forced-mate flag read the wrong eval row

- **Seed / phase:** none; quick 261122-kos (`quick/261122-kos-fix-forced-mate-eval-row-and-mate-in-1-s/`), with
  261122-jsf and 261122-l3u.
- **Discovered:** 2026-11-22, tactic-tagging review.
- **Gap:** `has_forced_mate` read `positions[n+1]` / `positions[n]` instead of `[n]` / `[n-1]`; mate in 1 was also
  stripped by the gate. Wrong or missing mate tags.
- **Size:** 2,127 of 36,087 flaws for user 28; prod-wide size not recorded separately.
- **Cause:** **one-ply-off** (row index vs post-move convention).
- **Prevention:** one accessor for "eval of position Q" (SEED-261202-e4n).
- **DBs:** prod and benchmark.
- **Fix:** folded into the Phase 252 prod retag (2026-12-02, single machine, 7 h 21 min).
- **Canary:** l since Phase 275 (a mate tag without a mate score for the right side on the right row; the share
  of mate flaws that carry a mate tag is a minimum). Unit tests `TestDetectTacticForFlawForcedMatePov`,
  `TestForcedMateExemptions`.
- **State:** prod **done**; benchmark **done** by its full retag 2026-12-07 (see #21).

### 18. Short stored engine lines

- **Seed / phase:** [SEED-261112-s4v](seeds/closed/SEED-261112-s4v-short-stored-engine-lines.md),
  [Phase 252](phases/252-short-engine-line-repair-backfill-seed-261112-s4v/252-CONTEXT.md).
- **Discovered:** 2026-11-12, Phase 250 labelling (facepalm set-6 label #176 showed a 1-ply line); the owner had seen
  short lines on the board before. Present since PV storage began (June 2026).
- **Gap:** stored Stockfish lines truncated to 1-2 plies; the line blobs walked from them were 1-3 nodes long, so
  tactic tags, puzzle solutions and the facepalm rule read truncated lines. The opening cache kept spreading short
  lines into new games.
- **Size:** 27.3% of all stored lines (prod sample). About 3.4M `game_positions.pv` rows, 1-element blobs in
  14.5% / 15.8% of 7.65M flaws, about 1.4M opening-cache rows. Evals carried bound noise too (median 4 cp, not
  repaired, by decision D-05).
- **Cause:** python-chess merges every info line; when the node limit landed during an aspiration re-search, the
  last line was a `lowerbound`/`upperbound` line with a 1-2 move pv. **Not one-ply-off.**
- **Prevention:** a fill-rate canary on line length from the day `pv` storage shipped. The lines were short from
  the first day, so there was never a healthy baseline to regress from; this is why Phase 272 added the rule that a
  phase adding a pipeline-written column adds its canary.
- **DBs:** prod and benchmark.
- **Fix:** forward fix releases #471 to #473 (2026-11-12), short share in new games 26.9% to 1.8%. Repair in three
  passes, each single machine plus fleet:
  1. line re-search, `scripts/repair_short_lines.py repair`, single machine (Linux box, then the 32-thread Windows
     box);
  2. blob re-walk, `feed` NULLs repaired lines newest-first and the tier-4 fleet rebuilds them;
  3. node-0 second-move pass (D-16), same feeder and fleet; then `retag_flaws.py`, single machine.
- **Duration:**
  - prod line repair 2026-11-12 to 2026-11-18 (6 days, 1,056,391 games, residue 25 rows);
  - prod re-walk 2026-11-19 to 2026-12-01 (294 h, 899,825 games, about 4M lines);
  - prod node-0 pass 2026-12-01 to 2026-12-02 (about 1 day, 131k lines);
  - prod retag 2026-12-02 (7 h 21 min, 8,173,245 flaws, 340,479 changed);
  - benchmark line repair 2026-11-14 to 2026-11-16;
  - benchmark re-walk 2026-12-02 06:24 to 2026-12-08 16:55 UTC (155 h, 124,823 games, 574,571 lines, 157
    eval or flaw-set changes, gates PASS; `reports/line-repair/feed-benchmark-lane-full-20261208T1655Z.md`);
  - benchmark node-0 pass: dry run 2026-12-09 selected 0 lines (the re-walk ran with the D-16 fix live), so no
    pass ran (`reports/line-repair/feed-benchmark-lane-node0-dryrun-20261209T1818Z.md`);
  - benchmark retag 2026-12-07 (see #21); lines the re-walk finished after it were tagged by tier 4 on write.
  - Prod total about three weeks.
- **Canary:** d (short lines among lines that can be longer, since 2026-12-04; reading 0.16%).
- **State:** prod **done** (1-element missed blobs 15.8% to 0.53%). Benchmark **done** 2026-12-08 (re-walk drained,
  node-0 pass empty, retag run); §5 tactic zones refit 2026-12-09 (Phase 252 plan 09). Phase 252 closed
  2026-12-09. The flaw-zone refresh after the bullet tranche is done 2026-12-27 (252-11-SUMMARY). Not repaired: the
  lane games of blitz (all 98k) and of bullet analysed before 2026-11-13 (about 43k); later ones ran on the fix. Planned in
  [SEED-261227-t3b](seeds/SEED-261227-t3b-blitz-bullet-lane-repair-and-ranges.md).

### 17. Platform accuracy and ACPL in the computed columns

- **Seed / phase:** [SEED-202](seeds/closed/SEED-202-phase-241-suspected-bugs.md) item 2.
- **Discovered:** 2026-10-17.
- **Gap:** chess.com and lichess accuracy/ACPL landed in our computed columns instead of `*_imported`.
- **Size:** 14,103 rows fixed of 15,289 measured that morning.
- **Cause:** normalization wrote the canonical columns. **Not one-ply.**
- **Prevention:** a column-ownership test (import writes only `*_imported`).
- **DBs:** prod.
- **Fix:** one UPDATE on prod, single machine. Duration not recorded.
- **Canary:** i ("games with moves without accuracy or ACPL") catches missing values, not leaked ones.
- **State: done, residue.** 0 leaked rows remain; about 1,186 platform values were overwritten by the drain before
  the fix and are lost.

### 16. Lichess evals overwritten by the tier-4 claim

- **Seed / phase:** [SEED-202](seeds/closed/SEED-202-phase-241-suspected-bugs.md) item 1 (from the Phase 241
  inventory §7.2).
- **Discovered:** 2026-10-17 (flagged in the Phase 241 audit, verified on prod the same day). Damage spans June to
  October 2026.
- **Gap:** our engine evals written over lichess `%eval`s while `lichess_evals_at` stayed set, so provenance lied.
- **Size:** about 4,000 games below 50% match with their PGN evals; the repair flagged 3,586 games of 229 users.
- **Cause:** the bundled tier-4 claim hard-coded `is_lichess_eval_game=False`. **Not one-ply** (18 one-ply-shifted
  games seen in the scan were attributed to the known convention issue).
- **Prevention:** derive provenance from the row, never hard-code it on a claim object.
- **DBs:** prod. Benchmark not checked.
- **Fix:** `scripts/fix_lichess_eval_provenance.py`, single machine, NULLs `lichess_evals_at` so the games count as
  analysed by us. Released in #427. Duration not recorded.
- **Canary:** m since Phase 275 (every stored eval of a lichess-eval game against its PGN's `[%eval]` comment;
  0 of 4,217 evals of the day and 0 of 2,483 in the older slice on 2026-12-06).
- **State: done, residue.** The original lichess evals were not restored (the games now carry our evals, which is
  consistent, not missing). 40 of 40 spot-checked ids correct. Guard: test in `tests/services/test_eval_queue.py`.

### 15. Short checkmates never classified

- **Seed / phase:** none; quick 260927-ajg (`quick/260927-ajg-fix-short-checkmate-oracle-bug-and-re-de/`).
- **Discovered:** 2026-09-27 by `/db-report` Check E (`reports/db-stats/db-report-prod-2026-09-27.md`).
- **Gap:** 4-9 ply checkmate games stamped analysed with no oracle columns, no accuracy and no `game_flaws`.
- **Size:** 1,014 games in the report, 1,070 candidates at repair time.
- **Cause:** **partly one-ply**: the coverage denominator counted the row before the mating move, which under the
  post-move convention holds the mated position's eval (always NULL). Same class as SEED-049.
- **Prevention:** one shared "unevaluable rows" helper for the hole counter and the coverage check.
- **DBs:** prod.
- **Fix:** `backfill_flaws.py --oracle-gap`, single machine, clearing `blobs_completed_at` so the tier-4 fleet
  re-blobbed the games. 2026-09-27 06:37 to 07:39 UTC (about 1 h).
- **Canary:** f (count columns NULL on a game with moves).
- **State: done, residue:** 1,016 filled, 54 left (non-standard-start games without evals; 56 in the 2026-11-20
  db-report). The planned post-deploy re-run is not recorded.
- **Residue found 2026-12-15** (`reports/db-stats/db-report-prod-2026-12-15.md`, Check A): 6 lichess-eval checkmates of
  7-9 plies (1871151, 2218885, 2218888, 2395971, 2448148, 2590447), analysed 2026-07-24 to 2026-09-25, have count columns
  but no flaw rows. `--oracle-gap` selects on NULL count columns, which lichess had filled at import. Repaired
  2026-12-15 14:56 UTC with `backfill_flaws.py --stale-flaws` per user and day: 6 games, 7 flaw rows added, 0 errors,
  counts and rows agree. Left over, as in #26: the position rows hold no pv, so tier 4 wrote the `[]` sentinel on
  both lines of all 7 flaws (they need a search), and the 6 games wait for `scripts/backfill_maia_flaws.py`
  (Maia and facepalm stamps empty). Another 4 short lichess-eval games (2361825, 2701033, 3234427, 3234616; 9-13 plies, no checkmate) also had no flaw rows because lichess gave their
  last moves no eval: same defect as #31, repaired with it on 2026-12-15.

### 14. Tactic tags on losing lines and cook-port bugs

- **Seed / phase:** [SEED-165](seeds/closed/SEED-165-tactic-tagger-real-game-precision.md),
  [Phase 221](milestones/v2.18-phases/221-tactic-tagger-real-game-precision-winning-floor-predicate-ti/221-CONTEXT.md).
- **Discovered:** 2026-09-12.
- **Gap:** 11% of allowed tags fired where the tagging side was losing (78% of allowed sacrifices, about 60k rows);
  discovered-attack depth stored as k-1 on every row. Sub-incident: the D-05 sacrifice-persistence rule dropped real
  sacrifices; only an owner spot-check caught it, retired in plan 08.
- **Cause:** forcing gate skipped when `pre_flaw_eval_cp` was None, no winning floor, seven cook.py port
  divergences. Not an eval ply shift (the depth bug is an index off-by-one).
- **Prevention:** a real-game hand-labelled gate next to the puzzle fixture from the start.
- **DBs:** prod and benchmark.
- **Fix:** `retag_flaws.py`, single machine. Prod 4,764,060 flaws, 246,112 changed, 3 h 17 min, ending 2026-09-13
  02:29 UTC. Benchmark 4,875,454 examined, 59,361 changed, 2026-09-13, duration not recorded.
- **Canary:** none daily. `fixtures/tagger/realgame_tags.csv` gate and `/tactic-tagger-report` on demand.
- **State: done** (losing-line share 10.7% to 0.01%; sacrifice real-share 0.385 against 0.8, accepted).

### 13. Opening eval cache poisoned

- **Seed / phase:** [SEED-164](seeds/closed/SEED-164-opening-eval-cache-poisoned-legacy-evals.md),
  [Phase 220](milestones/v2.18-phases/220-opening-eval-cache-repair-two-source-confirmation/220-CONTEXT.md).
- **Discovered:** 2026-09-09, spurious ply-5/6 blunders in game 2356581.
- **Gap:** wrong-position evals (typically about +300) in the first-write-wins `opening_position_eval` cache; every
  engine game reaching such a position at ply <= 20 copied them in, making fake lucky/squandered blunder pairs.
- **Size:** 2,215,868 cache rows audited, 4,097 repaired; 11,286 bad `game_positions` cells in 10,071 games; 13,197
  games re-classified, 7,191 spurious blunders removed and 590 added (67,339 to 60,741), 284+ users.
- **Cause:** evals from the first drain days (2026-06-14 to 06-16) frozen in by the cache backfill (`DISTINCT ON`
  without `ORDER BY`) and first-write-wins. Values cluster at a piece's worth, consistent with a one- or two-ply
  hash-to-eval misalignment around a capture: **suspected one-ply**, never proven.
- **Prevention:** never let one engine write become canonical (two sources from day one); deterministic `ORDER BY`
  in every backfill.
- **DBs:** prod (the benchmark cache was empty).
- **Fix:** `scripts/opening_cache_repair.py`, single machine over the tunnel; 2026-09-10 11:36 to 09-11 13:23 UTC
  (about 26 h, 14 h of engine time).
- **Canary:** g (cache rows with disagreements, since 2026-12-04), `/db-report` Check C on demand.
- **State: done, residue:** 163 games failed re-derive (158 waiting on the drain), 17 rows pending (checkmate
  terminals); the cohort beyond ply 20 was measured and left alone (NO BUILD). The `disagreements >= 2` watch in
  `STATE.md` is now covered by canary g.

### 12. Benchmark lichess-arm games stamped after one analysed ply

- **Source:** `debug/resolved/tier3-branch-b-one-ply-stamp.md`.
- **Discovered:** 2026-08-22.
- **Gap / size:** 8 classical lichess-arm benchmark games stamped complete with 1 best move and 0 pvs each.
- **Cause:** `BENCHMARK_HOMOGENIZE_EVAL_SOURCE` forced a flag that two SEED-076 heuristics misread. **Not one-ply**
  (the name means one ply analysed).
- **DBs:** benchmark only; prod verified unaffected.
- **Fix:** code; `212-STAMP-RESET-PLAN.md` proposed, not executed.
- **State:** 8 games **not repaired** (small; may be covered by #20's benchmark run if they match its selection).

### 11. Lichess best moves orphaned

- **Seed / quick:** [SEED-115](seeds/closed/SEED-115-import-pipeline-backfill-cleanup.md); quick 260719-fsz
  (`quick/260719-fsz-ensure-every-fully-analyzed-game-gets-be/`).
- **Discovered:** 2026-07-19.
- **Gap:** analysed lichess games without best moves.
- **Size:** about 12,643 non-guest lichess games.
- **Cause:** the tier-4b self-heal predicate excluded lichess-eval games (during a Maia-down window). **Not one-ply.**
- **Prevention:** a coverage query per completion column.
- **DBs:** prod.
- **Fix:** server-side self-heal lanes, no script; drained by 2026-07-23 (SEED-115).
- **Canary:** a reads engine games only; the lichess-eval lines of i cover lines and blobs, not best moves.
- **State: done.**

### 10. Opening-flaw PVs lost by the lease

- **Seed / quick:** [SEED-076](seeds/closed/SEED-076-drain-timeout-hole-hardening.md); quick 260703-qgp
  (`quick/260703-qgp-fix-seed-076-follow-up-cache-pv-in-openi/`).
- **Discovered:** 2026-07-03, right after SEED-076 shipped.
- **Gap:** opening flaws whose blob could not be built because the lease omitted cached opening positions and their
  pv was not kept.
- **Cause:** the opening-cache variant of #20's defect 1. **Not one-ply.**
- **Fix:** the cache stores the pv (260703-qgp). A repair of games analysed in between is not recorded; the general
  case of the same mechanism stayed open until #20.
- **Canary:** b covers this class today.
- **State:** fixed going forward; repair not recorded (likely inside #20's `[]` work list, unverified).

### 9. Local drain re-minted ungated tactic tags

- **Seed / quick:** [SEED-075](seeds/closed/SEED-075-local-drain-ungated-tactic-tags.md); quick 260702-lml.
- **Discovered:** 2026-07-02.
- **Gap / size:** tags written without the forcing-line gate, 75 rows (about 9 the day before).
- **Cause:** `blobs_pending` never passed on the local drain path. **Not one-ply.**
- **Fix:** code fix, then self-heal through the tier-4 lottery (server and fleet).
- **Canary:** none.
- **State: done, residue** (about 9 of 3.36M rows carried as a known gap; later full retags of 2026-09-13 and
  2026-12-02 re-gated all tags).

### 8. Pin depth stored as a board index

- **Seed:** [SEED-057](seeds/closed/SEED-057-pin-gate-parity-and-depth-index-bug.md).
- **Discovered:** 2026-06-19.
- **Gap:** pin tag depth stored as a board index instead of a move index; pin-gate parity wrong.
- **Cause:** index convention, **partly one-ply-like** (not an eval shift).
- **Fix:** code; the dev re-backfill was deferred and no prod repair is recorded.
- **State:** probably healed by the full retags of 2026-09-13 and 2026-12-02, which recompute depth with current
  code. Not verified.

### 7. Opening flaws without a PV

- **Seed:** [SEED-056](seeds/closed/SEED-056-opening-flaw-pv-gap-engine-games.md).
- **Discovered:** 2026-06-18.
- **Gap / size:** 5,570 opening flaws on engine games without a pv.
- **Fix:** backfill 2026-06-18, server drain second pass 2026-06-20.
- **Canary:** i (flaws without a stored line).
- **State: done.**

### 6. `lichess_evals_at` never stamped at import

- **Quick:** 260616-pjh (`quick/260616-pjh-stamp-lichess-evals-at-at-import-time-fo/`).
- **Discovered:** 2026-06-16.
- **Gap:** imported lichess games with `%eval` not flagged as lichess-eval, so they were queued for engine analysis
  and the provenance split was wrong.
- **Size:** 5,152 of user 95's 19,705 lichess games; prod-wide size not recorded.
- **Cause:** only a one-time migration set the column. **Not one-ply.**
- **Prevention:** a test that the import path sets every provenance column.
- **Fix:** code only. The backfill UPDATE was "flagged, not run".
- **State:** fixed going forward; backfill **not run**. Most affected games were probably analysed by our engine
  since, which makes them consistent "analysed by us" games. Worth one prod query to confirm.

### 5. Eval holes stamped complete

- **Seeds / quick:** [SEED-045](seeds/closed/SEED-045-bounded-retry-full-eval-drain-holes.md),
  [SEED-049](seeds/closed/SEED-049-game-ending-ply-false-hole.md),
  [SEED-076](seeds/closed/SEED-076-drain-timeout-hole-hardening.md),
  [SEED-139](seeds/closed/SEED-139-eval-hole-prevention.md); quick 260703-nux, 260725-da3, 260805-m73.
- **Discovered:** 2026-06-14 (1,262 games), 2026-07-03 (user 218: 36 games, 642 opening holes), 2026-07-25 (2,351
  engine games with mid-game holes, median 25 per game).
- **Gap:** games stamped fully analysed with NULL evals inside.
- **Size:** see above; about 99% of all holes ever submitted came from two Hetzner workers (863k and 722k holes;
  hole rates 62.9% and 38%).
- **Cause:** unconditional completion stamp (before Phase 119), then the Path C rule stamping after
  `MAX_EVAL_ATTEMPTS`; holes from the 5 s search timeout on slow workers. **Partly one-ply:** SEED-049's false holes
  came from the post-move shift moving the terminal NULL to `max_ply - 1` (nothing was missing there).
- **Prevention:** never stamp complete with holes; per-worker hole-rate telemetry from the first remote worker.
- **DBs:** prod.
- **Fix:** `resweep_holed_games.py --db prod` on a single machine re-armed games; the server drain and the remote
  fleet refilled them. Since 2026-08-05 a daily server-side resweep plus a worker retry pass. Durations not recorded.
- **Canary:** e (missing eval on a searchable row, since 2026-12-04) plus the daily resweep and
  `worker_heartbeats.holes_submitted`.
- **State: done** (0 holed games among 187k recent games on 2026-08-05).

### 4. Analysed lichess games got no flaw PVs

- **Seed:** [SEED-043](seeds/closed/SEED-043-lichess-best-move-pv-backfill.md); evidence in
  `todos/completed/2026-06-13-verify-117-flaw-pv-coverage.md`.
- **Discovered:** 2026-06-13.
- **Gap / size:** 0% pv coverage on analysed lichess games (15 games, 126+ flaws at the time).
- **Cause:** the eval-preservation filter dropped `flaw_ply + 1` before the engine pass. **Not one-ply** in the eval
  sense.
- **Fix:** code (D-117-13); the population went into the SEED-043 lichess backfill (about 43k games).
- **Canary:** i, lichess-eval lines (often `low n`).
- **State: done.**

### 3. Flaw eval off-by-one on engine games

- **Seed / phase:** [SEED-044](seeds/closed/SEED-044-flaw-eval-offbyone-engine-games.md),
  [Phase 117.1](milestones/v1.26-phases/117.1-flaw-eval-convention-fix/117.1-CONTEXT.md) (and 117.2, see
  `117.2-DEPLOY-HANDOFF.md`).
- **Discovered:** 2026-06-13.
- **Gap:** flaws wrong or missing on every engine-analysed (chess.com) game; best move and flaw pv misaligned. An
  earlier flaw backfill (33,742 games, 221k rows) had re-applied the same misalignment.
- **Size:** about 4.5k games, 218k positions, 12.8k flaws, 101 jobs wiped; 117.2 wiped 3,497 more games (3 users).
- **Cause:** **one-ply-off**: the drain stored the pre-move eval, the classifier assumed post-move (lichess `%eval`
  is post-move).
- **Prevention:** one documented storage convention and cross-source fixtures (lichess vs engine) on the same game.
- **DBs:** prod (no benchmark engine lane existed yet).
- **Fix:** clean-slate data migrations, then re-analysis by the server-side drain. Estimated about 24 h; actual
  duration not recorded.
- **Canary:** j.1 and j.3 (since 2026-12-04) would catch a shift or sign flip; regression fixtures 1420780, 1073118,
  640092.
- **State: done** (post-deploy checks in `117.1-POST-DEPLOY.md` left as open checkboxes).

### 2. Chess.com archive months silently skipped

- **Seed / phase:** none; `debug/resolved/prod-import-missed-games.md` and quick 260806-p9n
  (`quick/260806-p9n-fix-chess-com-404-archive-skip-add-sentr/`).
- **Discovered:** 2026-04-25 (5xx) and 2026-08-06 (404, Sentry FLAWCHESS-39, 11 occurrences since 2026-04-25).
- **Gap:** games never imported.
- **Size:** user 11 lost 16 games (5xx); user 327 lost month 2025/11 (404). Other affected users not recorded.
- **Cause:** a failed archive fetch still advanced `last_synced_at` and the backward-walk cursor. **Not one-ply.**
- **Prevention:** never advance a cursor past a fetch that did not succeed.
- **DBs:** prod.
- **Fix:** code only (retry or raise; skip-but-remember with a cursor clamp; Sentry context on skips).
- **Canary:** none. Canary h checks fields of imported games; missing games need platform API calls (Phase 272 D-07).
- **State: not repaired.** User 11's cursor reset and re-sync not recorded as done; user 327's recovery is a
  HUMAN-UAT item blocked on chess.com.

### 1. Smaller import defects

| Defect | Date | Size | Fix | State |
|---|---|---|---|---|
| 600 s games bucketed as blitz (`quick/260322-kpe-...`) | 2026-03-22 | not recorded | Alembic data migration over 11 time-control patterns | done |
| Global games unique constraint: a second user importing the same account got 0 games (quick 260320-nku) | 2026-03-20 | not recorded | constraint migration | fixed; re-imports not recorded |
| Lichess `perfType` filter: 191 of 1,201 games fetched (`debug/archive/lichess-import-truncated-191-of-1201.md`) | 2026-04-05 | 1,092 standard games missed for one user | code | repair not recorded |
| Impossible chess.com boards (quick 260914-w1m) | 2026-09-14 | 12 games, 47 flaws with garbage evals | none, left in place on purpose | accepted |

Canary h (since 2026-12-04) checks field completeness of new imports per platform: no positions, ply-count
mismatch, ply gaps, clocks, time-control bucket, rating, ECO.

## Known gaps without a repair

- **Entry-eval readers one move late** ([SEED-261202-e4n](seeds/closed/SEED-261202-e4n-strict-entry-eval-readers.md)).
  Endgame and middlegame-entry readers take the eval from the entry row, which for full-pass games is the eval
  after the entry move. About 6% of endgame spans are misfiled (7.7% bucket difference against a 1.9% noise floor
  on 1,655 spans). **One-ply.** Unblocked: #20 and #28 are repaired (2026-12-09).
- **Old missed lines stored as `[]` although the flaw row holds a pv** (counted 2026-12-16 on prod): 2,037 lines in 1,643
  games besides #32, 1,865 of them engine games. All were analysed by 2026-12-02 and got their blob stamp by 2026-12-08;
  canary i reads 0 for engine games since, so nothing is added. Cause not traced; it looks like a leftover of #20 and
  #28 (a pv written after the `[]`). Only the pv length (2 plies or more) was checked, not that it walks.
- **Mate tags booked for the side that is being mated, lichess-eval games** (found 2026-12-06 by the Phase 275
  review). In a lichess-eval game the score is lichess's and the line is our engine's. When our line ends in a
  mate by the OTHER side, `detect_generic_mate` still fires and the tag passes the winning floor (mate motifs have
  none). One verified case on dev (game 437167, ply 135). Prod size not measured: at most the 5 of 2,337 allowed
  mate tags that sit on a centipawn score in 14 days of lichess-eval games. No repair planned; the lichess-eval
  `l` lines of the health check print the count as info.
- **Label reproducibility** ([SEED-261112-f7q](seeds/SEED-261112-f7q-mistake-blunder-label-reproducibility.md)):
  about 25% of mistake/blunder labels flip between two fresh searches. Engine noise, not a gap; listed so it is
  not mistaken for one.

## Canary coverage, what is still blind

- **Benchmark DB:** no daily canary (Phase 272 D-03). Every benchmark incident here was found by hand.
- **Games never fetched** from a platform (#2): no canary; needs API calls.
- **Tag quality** (#14, #9): no daily check. Fill rates of tags are read (i), and the mate tags of engine games
  are held to the mate score (l, Phase 275; shown and not judged for lichess-eval games); whether any other tag
  names the right motif is not checked.
- **Evals plausibly but slightly wrong:** only a nightly fresh-engine re-search would catch them (deferred, Phase
  272 D-02).
- **Old data:** canaries a to j read the last 24 h, so they guard against regressions, not against gaps already
  stored (the June count mismatches, #6). `/db-report` Section 3 is the on-demand check for those. Canaries k, l
  and m (Phase 275) also read one in 500 of all analysed games a day, about 2,300 games: enough to notice a defect
  in one percent of old games within a day or two, too few to find a single damaged game (a given game comes round
  every 500 days). Canary n (Phase 275) reads the game row of EVERY game each day, but only the columns of that
  row (and, for a game that holds results without its stamp, whether its rows hold evals): results of an analysis
  on a game without evals, the stamp order, the time-control bucket.
- **Shown, not judged yet** (Phase 275): the fill of `game_best_moves` (p) and the flaw rate at an endgame entry
  (q) print numbers without a verdict until a week of readings gives them thresholds.
- **Checks measured and not built** (Phase 275, kept in
  [SEED-261206-c9k](seeds/SEED-261206-c9k-consistency-canaries.md)): a hole rate per worker, the checks as the
  exit gate of a repair script.
- **Weekend blind spot:** a fixed 24 h window misses games completed while the owner's PC is off for longer
  (Phase 272 deferred item).

## Keeping this file current

Incidents are numbered in order of discovery (oldest is #1) and listed newest first, in the overview table and in
the Incidents section. A new incident takes the next number and goes on top of both; existing numbers never change.
Add an entry when a seed or a phase repairs stored data, and update the State column when a repair run finishes.
The Phase 272 close-phase rule (a new pipeline-written column ships with its canary line) is the main prevention
step; this register is the record of what slipped through before it.
