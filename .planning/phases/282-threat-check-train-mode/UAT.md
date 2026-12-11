# Phase 282 UAT: owner legs, decisions and questions

The phase was implemented autonomously (CONTEXT.md, "Working mode"). This file collects everything the
owner answers in one human UAT before the merge. Claude's recommendation stands unless the owner says
otherwise.

## Owner legs

Filled in as the phase proceeds (rule-round sheet, Spike's steps, Score % verdict, phone check, prod
pool fill).

## Decisions and questions for the owner

Each item: what came up, what was decided and why, and what the alternative would be.

### Step 1: rules version and reports

- **Q-1 A report stores the rules version of the key the trainer saw**, i.e. the window's
  `rules_version`, not the version the server runs when the report is sent. Reason: an open session is
  played out on the key it was served with (D-12), so after a bump the two can differ, and the triage
  needs to know which rules produced the key that was disagreed with. Alternative: the server's current
  version (loses that).
- **Q-2 A pool window of older rules that was already served to someone is kept, and its anchor is not
  prepared again for the pool.** Deleting it would cascade into the served history (D-03: never
  regraded, never lost), and the pool's unique index allows one window per anchor. Cost: every rule bump
  retires the pool anchors that were served at least once. Prod has far more candidate blunders than the
  pool uses (AC-11 measures it), so this is accepted. Alternative: a migration that adds the version to
  the unique index, so an anchor can exist once per version.
- **Q-3 Anchor rejections survive a rule bump.** A candidate whose one search did not confirm under
  older rules is not searched again under newer ones. A rule change could in principle confirm some of
  them, but round 5 moves about 1% of keys, and re-searching every rejection on each bump would cost
  far more engine time than it wins. Alternative: clear `threat_check_anchor_rejections` on a bump.
- **Q-4 The fingerprint test covers the registry, not grader code.** It hashes every key-relevant
  constant of `threat_check_rules.py` and every default of `GraderRules`. A change to grader code that
  is not behind a `GraderRules` switch would not trip it. The project's convention (every rule change
  is a switch measured against the labels) covers that, and the comment on `THREAT_RULES_VERSION` says
  so. Alternative: also hash the fixture's keys (trips on every new fixture entry, so it was left out).
- **Q-5 The triage sheet contains trainers' comments and is written under `reports/threat-check/` by
  default**, which is committed to a public repository. The script reads no user id or name, and the
  sheet's header says to read the comments before committing. Recommendation: keep the default (the
  rule-candidates sheets live there), and for a prod run pass `--out temp/threat-check/...` first.
  Alternative: default to the gitignored `temp/`.
- **Q-6 Only a reached question can be reported.** The API answers 404 for a question of the window the
  trainer never got to (its key is not shown on the solution), 409 while the window is open. A blank
  comment is stored as none.
- **Q-7 Copy of the report button (judgement output).** Button "Disagree?" (after sending:
  "Reported"), dialog title "Disagree with move N?", description "Threat Check is new and its answers
  are still being tuned. Your report goes straight to the people who tune them.", reasons as decided
  ("Not a real threat", "A threat was missed", "My answer should count"), comment placeholder "What did
  you see?", buttons Cancel / Send (Update when a report exists). No analytics event, also not for
  opening the dialog (D-13: the row is the record).
