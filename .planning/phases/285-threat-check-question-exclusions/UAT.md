# Phase 285 UAT: open legs

L-1 needs the owner's word (it writes to prod). None blocks the merge.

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
