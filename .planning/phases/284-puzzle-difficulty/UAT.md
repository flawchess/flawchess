# Phase 284 UAT: open legs

None blocks the merge. All three need the release on prod. L-1 done 2026-12-23, L-2 and L-3 open.

- **L-1 (criterion 12, owner or Claude, right after the deploy), done:** checked by the owner on prod, reported
  2026-12-23 without findings (the read-back query's result was not recorded here). The leg was: on flawchess.com start as a
  new guest, pick Beginner, start Personalized Puzzles. Expected: Hilda's welcome says the puzzles
  are easy; six puzzles, none a red herring; puzzle 1 has one good move that wins material. Read
  the session back (prod, read-only):
  `select so.position, so.source, gf.maia_best_prob from drill_solves so join games g on g.id = so.game_id join game_flaws gf on gf.game_id = so.game_id and gf.ply = so.ply and gf.user_id = g.user_id where so.session_id = <id> order by 1`.
  Expected: every `maia_best_prob` at 0.5 or more.
- **L-2 (criterion 13, Claude, after the deploy):** the first-session request of a new account
  stays near one second. Read the `/api/train/session` timings of guests' first sessions from
  Caddy or Sentry; before the deploy the band statement took 660 to 782 ms server side.
- **L-3 (criterion 14, to read from mid January 2027, together with the guest landing read of
  late February):** for first sessions started after the release, the completion rate and the
  share of good moves on puzzle 1, against the SEED-200 funnel and the 57% of all first attempts
  before. Also the share of registered first sessions without an own puzzle (the first known edge
  in SUMMARY.md; 18 to 44% expected).
