# Phase 285 UAT: open legs

L-1 needs the owner's word (it writes to prod). None blocks the merge.

- **L-1 done 2026-12-21** (owner's word, release #571, prod at `fc430b77`). Regrade dry run: 1,267
  windows, 647 regraded, 156 confirmed, 38 kept, 204 deleted, 222 needing the engine. Executing
  run (383 s, exit 0): 749 regraded in place, 166 confirmed, 57 kept, 295 deleted, 18 anchors
  rejected by verdict, 135 recorded as excluded by rules version 8, 72 windows with another key
  (82 questions, all from the 222 without stored evidence, which were searched again), 2,744
  Maia inferences, 321 questions not asked, none without an answer. Fill (1,579 s, exit 0): 325
  windows stored, every cell at 60 of 60, no sequence waiting for a regrade. Afterwards: 1,200
  version-8 pool sequences (1,067 unserved), no unserved sequence of an older version. Logs in
  `temp/threat-check/` (`regrade-prod-2026-12-21.log`, `fill-pool-2026-12-21.log`).
  The plan as written:
- **L-1 (owner's word, Claude runs it, right after the deploy):** the rule round on prod, from the
  main checkout at the deployed commit, tunnel open. Dry run first and report its numbers, then
  execute, then the fill (the deploy skill's step 8 has the commands, with `--group
  maia-inference`). Expected from the measurement of 2026-12-21 on 1,072 unserved pool sequences:
  about 770 regraded in place (72%), about 300 deleted, about 150 anchors recorded as excluded by
  rules version 8, no anchor rejected by verdict because of the two rules, about 2,400 Maia
  inferences. Then `fill_pool.py --db prod --execute` builds what was deleted (the summary's
  "excluded" column counts candidates the rules turned down).
- **L-2 (Claude, a few days after L-1):** when a later `fill_pool.py --db prod` (dry run) says
  sequences wait for a regrade, run the regrade once more (SUMMARY "Known edges", about 35
  sequences expected).
- **L-3 (to read on or after 2026-12-28, with Phase 283's L-1):** the share of threat questions
  trainers catch, for sequences of rules version 8 against version 7, and the Score % of the
  week. Before the phase 13% of the stored threat questions were of the kinds that are no longer
  asked.
