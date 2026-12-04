-- Data canaries of the daily health check: read-only SQL over the games that were imported
-- or analysed in the last day. Phase 271 (SEED-261202-k8r) added a, b and c; Phase 272
-- (SEED-261204-w3p) added d to j. WARN only, never FAIL.
--
-- How this file is run: bin/health_check.sh appends it to the SQL of its one read-only psql
-- call on the server (default_transaction_read_only=on), inside an unquoted shell heredoc.
-- tests/test_health_canaries.py runs the same statements against the test database.
-- Both depend on these rules:
--   * the only psql meta-command is "echo", and each echo line is followed by ONE statement;
--   * a dollar sign followed by a CANARY_ name in braces is a named constant from the top of
--     bin/health_check.sh, expanded by the shell. No other dollar sign, no backtick, no
--     backslash outside the echo commands and the one regular expression, and no line that
--     is just "SQL" (the heredoc's end). That holds for these comments too;
--   * SELECT only. CREATE TEMP TABLE is refused in a read-only transaction, so checks that
--     share a scan are several rows of one statement.
--
-- How to read a line: every check prints its count (n), its denominator (of), a value (the
-- share in percent unless the label says otherwise) and a verdict:
--   ok        inside its threshold
--   WARN      outside its threshold: see bin/morning_health_check.prompt.md
--   low n     the denominator is below its floor, the numbers are shown without a verdict
--   info      never judged: an exclusion that is counted so it cannot hide anything, or a
--             line about attempt-cap games, whose leftovers are expected
--   no games  the window holds no such game
-- A block that prints ERROR instead of rows did not run: the morning check reads that as a
-- finding. It happens when this file names a column that prod does not have yet (the file
-- runs from the local checkout, prod runs the deployed release).
--
-- Populations: "engine" = games analysed by our Stockfish (lichess_evals_at IS NULL) and
-- completed in the last CANARY_WINDOW_HOURS, guests excluded; "lichess-eval" = games whose
-- evals came from lichess, completed in the last CANARY_LICHESS_WINDOW_HOURS; "attempt cap" =
-- games of either kind stamped at the attempt cap (Path C). Windows key on full_evals_completed_at
-- and imported_at, never on blobs_completed_at (a probe on it ran over two minutes).
--
-- Ply conventions the checks rely on: ply is 0-based and White moves on even plies. Row P
-- holds the eval of position P + 1 (after the move) and the best move and stored line of
-- position P. The row with ply = ply_count is the final position: it never has a best move
-- or an eval. Row ply_count - 1 holds the eval of the final position, which is legitimately
-- NULL after checkmate and in some drawn end positions.

-- Eval-pipeline canaries (Phase 271). Three read-only queries over engine games completed
-- in the window; each prints its count AND its denominator, so a quiet day reads as quiet
-- (a window without such games prints no row for a and b).
-- games has no index on the value of full_evals_completed_at: each query seq-scans it
-- (measured on prod 2026-12-02: 1.3 s, 0.5 s, 0.5 s). If they grow, sample the games.
\echo [canary a: non-last rows without a best move, engine games completed in ${CANARY_WINDOW_HOURS} h]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} AS at_cap
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}')
    AND g.lichess_evals_at IS NULL AND NOT u.is_guest
), p AS (
  SELECT g.id, g.at_cap, gp.ply, gp.best_move, max(gp.ply) OVER (PARTITION BY gp.game_id) AS last_ply
  FROM g JOIN game_positions gp ON gp.game_id = g.id AND gp.user_id = g.user_id
), c AS (
  SELECT at_cap, count(DISTINCT id) AS games,
         count(*) FILTER (WHERE best_move IS NULL AND ply < last_ply) AS null_best_move,
         count(*) FILTER (WHERE ply < last_ply) AS non_last_rows
  FROM p GROUP BY at_cap
)
SELECT CASE WHEN at_cap THEN 'attempt-cap games' ELSE 'normal games' END AS kind, games,
       null_best_move, non_last_rows,
       round(100.0 * null_best_move / nullif(non_last_rows, 0), 2) AS pct,
       CASE WHEN NOT at_cap AND 100.0 * null_best_move / nullif(non_last_rows, 0) > ${CANARY_NULL_BEST_MOVE_WARN_PCT}
            THEN 'WARN' ELSE 'ok' END AS verdict
FROM c ORDER BY at_cap;
\echo [canary b: empty flaw lines whose node-0 row has no pv | all flaw lines]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} AS at_cap
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}')
    AND g.lichess_evals_at IS NULL AND NOT u.is_guest
), l AS (
  SELECT g.at_cap, f.user_id, f.game_id, f.ply AS node0, f.missed_pv_lines AS blob
  FROM g JOIN game_flaws f ON f.user_id = g.user_id AND f.game_id = g.id
  UNION ALL
  SELECT g.at_cap, f.user_id, f.game_id, f.ply + 1, f.allowed_pv_lines
  FROM g JOIN game_flaws f ON f.user_id = g.user_id AND f.game_id = g.id
), c AS (
  SELECT l.at_cap,
         count(*) FILTER (WHERE jsonb_typeof(l.blob) = 'array' AND jsonb_array_length(l.blob) = 0
                          AND gp.pv IS NULL) AS empty_without_pv,
         count(*) AS flaw_lines
  FROM l JOIN game_positions gp ON gp.user_id = l.user_id AND gp.game_id = l.game_id AND gp.ply = l.node0
  GROUP BY l.at_cap
)
SELECT CASE WHEN at_cap THEN 'attempt-cap games' ELSE 'normal games' END AS kind, empty_without_pv, flaw_lines,
       CASE WHEN NOT at_cap AND empty_without_pv > ${CANARY_EMPTY_LINE_WARN_COUNT} THEN 'WARN' ELSE 'ok' END AS verdict
FROM c ORDER BY at_cap;
\echo [canary c: games with a middlegame entry | flaw one ply before | at the entry | one ply after]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}')
    AND g.lichess_evals_at IS NULL AND NOT u.is_guest
), e AS (
  SELECT g.id, g.user_id, min(gp.ply) AS entry_ply
  FROM g JOIN game_positions gp ON gp.game_id = g.id AND gp.user_id = g.user_id
  WHERE gp.phase = 1 GROUP BY 1, 2
), c AS (
  SELECT count(*) AS games,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.entry_ply - 1)) AS flaw_before,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.entry_ply)) AS flaw_at,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.entry_ply + 1)) AS flaw_after
  FROM e
)
SELECT games, flaw_before, flaw_at, flaw_after,
       CASE WHEN games >= ${CANARY_MIN_ENTRY_GAMES}
                 AND 200.0 * flaw_at < ${CANARY_ENTRY_FLAW_WARN_PCT_OF_NEIGHBOURS} * (flaw_before + flaw_after)
            THEN 'WARN' ELSE 'ok' END AS verdict
FROM c;

-- Canaries e, j.1 and j.3 and the position-row lines of i (Phase 272): one scan of the
-- position rows of the day's engine games. Lichess-eval games are left out: their evals are
-- lichess's, not ours.
--   e    a row before ply_count - 1 with neither eval_cp nor eval_mate: a search that was
--        skipped or lost. Attempt-cap games are counted apart, their holes are expected.
--   i    states a correct write can never produce: an eval on the final-position row (the
--        evals sit one row too low), a row with both a cp and a mate score, and position
--        rows in a game without a ply count (e and j.3 find their rows through ply_count).
--   j.1  the mover loses a little with every move, so the mean eval after White's moves
--        (even rows) is below the mean after Black's (odd rows). A shifted or sign-flipped
--        eval swaps or flattens that gap. The level of both means depends on who played;
--        the gap does not.
--   j.3  the eval of the position before the last move (row ply_count - 2) against the
--        result: its sign in resignations, a mate score for the winner in checkmates.
\echo [canaries e, i, j.1, j.3: position rows of engine games completed in ${CANARY_WINDOW_HOURS} h]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.ply_count, g.termination::text AS termination,
         CASE g.result::text WHEN '1-0' THEN 1 WHEN '0-1' THEN -1 END AS winner_sign,
         CASE WHEN g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} THEN 1 ELSE 0 END AS kind
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}')
    AND g.lichess_evals_at IS NULL AND NOT u.is_guest
), c AS (
  SELECT g.kind,
         count(*) AS all_rows,
         count(*) FILTER (WHERE g.ply_count IS NULL) AS rows_without_ply_count,
         count(*) FILTER (WHERE gp.ply < g.ply_count - 1) AS searchable_rows,
         count(*) FILTER (WHERE gp.ply < g.ply_count - 1 AND gp.eval_cp IS NULL AND gp.eval_mate IS NULL) AS eval_missing,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 1) AS final_eval_rows,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 1 AND gp.eval_cp IS NULL AND gp.eval_mate IS NULL) AS final_eval_missing,
         count(*) FILTER (WHERE gp.ply = g.ply_count) AS last_rows,
         count(*) FILTER (WHERE gp.ply = g.ply_count AND (gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL)) AS eval_on_last_row,
         count(*) FILTER (WHERE gp.eval_cp IS NOT NULL AND gp.eval_mate IS NOT NULL) AS cp_and_mate,
         count(gp.eval_cp) AS cp_rows,
         count(gp.eval_cp) FILTER (WHERE gp.ply % 2 = 0) AS cp_rows_after_white,
         avg(gp.eval_cp) FILTER (WHERE gp.ply % 2 = 0) AS mean_after_white,
         avg(gp.eval_cp) FILTER (WHERE gp.ply % 2 = 1) AS mean_after_black,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 2 AND g.termination = 'resignation' AND g.winner_sign IS NOT NULL
                          AND (gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL)) AS resign_games,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 2 AND g.termination = 'resignation'
                          AND sign(coalesce(gp.eval_mate, gp.eval_cp)) = g.winner_sign) AS resign_agree,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 2 AND g.termination = 'checkmate' AND g.winner_sign IS NOT NULL) AS mate_games,
         count(*) FILTER (WHERE gp.ply = g.ply_count - 2 AND g.termination = 'checkmate'
                          AND sign(gp.eval_mate) = g.winner_sign) AS mate_agree
  FROM g JOIN game_positions gp ON gp.game_id = g.id AND gp.user_id = g.user_id
  GROUP BY g.kind
)
SELECT k.games, v.chk AS "check", coalesce(v.n, 0) AS n, coalesce(v.of, 0) AS of, round(x.value, 2) AS value,
       CASE WHEN c.kind IS NULL THEN 'no games'
            WHEN k.kind = 1 OR (v.lo IS NULL AND v.hi IS NULL) THEN 'info'
            WHEN coalesce(v.of, 0) < v.floor THEN 'low n'
            WHEN v.own AND x.value IS NULL THEN 'WARN'
            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM (VALUES (0, 'engine'), (1, 'attempt cap')) AS k(kind, games)
LEFT JOIN c ON c.kind = k.kind
CROSS JOIN LATERAL (VALUES
  (1, 'e rows before the final position without an eval',
      c.eval_missing, c.searchable_rows, NULL::numeric, false, 0, NULL::numeric, ${CANARY_MISSING_EVAL_WARN_PCT}::numeric),
  (2, 'e   not judged: final-position eval missing (legitimate after checkmate and some draws)',
      c.final_eval_missing, c.final_eval_rows, NULL, false, 0, NULL, NULL),
  (3, 'i eval on the final-position row (evals one row too low)',
      c.eval_on_last_row, c.last_rows, NULL, false, 0, NULL, ${CANARY_IMPOSSIBLE_ROW_WARN_PCT}),
  (4, 'i rows with both a cp and a mate score',
      c.cp_and_mate, c.all_rows, NULL, false, 0, NULL, ${CANARY_IMPOSSIBLE_ROW_WARN_PCT}),
  (5, 'i position rows of a game without a ply count',
      c.rows_without_ply_count, c.all_rows, NULL, false, 0, NULL, ${CANARY_IMPOSSIBLE_ROW_WARN_PCT}),
  (6, 'j.1 not judged: mean eval after White''s moves in cp (value), rows with a cp eval (n)',
      c.cp_rows_after_white, c.cp_rows, c.mean_after_white, true, 0, NULL, NULL),
  (7, 'j.1 not judged: mean eval after Black''s moves in cp (value), rows with a cp eval (n)',
      c.cp_rows - c.cp_rows_after_white, c.cp_rows, c.mean_after_black, true, 0, NULL, NULL),
  (8, 'j.1 mean eval after Black''s moves minus after White''s, in cp (value)',
      c.cp_rows_after_white, c.cp_rows, c.mean_after_black - c.mean_after_white, true,
      ${CANARY_MIN_EVAL_ROWS}, ${CANARY_EVAL_GAP_MIN_CP}, NULL),
  (9, 'j.3 resignations where the eval before the last move has the winner''s sign',
      c.resign_agree, c.resign_games, NULL, false, ${CANARY_MIN_RESULT_GAMES}, ${CANARY_RESIGN_EVAL_AGREE_MIN_PCT}, NULL),
  (10, 'j.3 checkmates where the eval before the last move is a mate for the winner',
      c.mate_agree, c.mate_games, NULL, false, ${CANARY_MIN_RESULT_GAMES}, ${CANARY_MATE_EVAL_AGREE_MIN_PCT}, NULL)
) AS v(ord, chk, n, of, val, own, floor, lo, hi)
-- The own flag marks a line whose value is not a share. A value that cannot be computed although
-- its floor is met (no cp eval at all after one colour's moves) is a WARN, not a quiet line.
CROSS JOIN LATERAL (SELECT CASE WHEN v.own THEN v.val ELSE 100.0 * v.n / nullif(v.of, 0) END AS value) AS x
WHERE k.kind = 0 OR c.kind IS NOT NULL
ORDER BY k.kind, v.ord, v.chk;

-- Canaries d, f and j.2 and the flaw-row and game-row lines of i (Phase 272): one read of
-- the flaws of the day's games, each with the three position rows around it (index lookups,
-- as in canary b).
--   d    a stored line of CANARY_SHORT_LINE_MAX_PLIES plies or fewer (the Phase 252 defect:
--        27% of lines before the fix). A line from a mate-in-1 position cannot be longer
--        (the eval of the line's position sits one row earlier): those are counted apart
--        and not judged. A short line from a longer mate is NOT excused. Lines that start
--        on one of the game's last three rows are short more often for good reasons (the
--        game is about to end in a draw or a mate), so they are judged apart with their
--        own, wider threshold instead of being dropped.
--   f    the mistake and blunder counts on games against the game_flaws rows, per colour
--        (White's flaws are on even plies), and count columns that are NULL on a game with
--        moves. On lichess-eval games a mismatch is shown but not judged.
--   i    the share of empty values per column the pipeline writes, each under the condition
--        that makes a value due: the pass's completion stamp, a rating on both sides for
--        Maia, a clock on the move for tempo. The remainder is printed as "not judged".
--        A pass that stops stamping would empty its own denominators, so the games still
--        waiting for the blob pass and for the Maia and facepalm passes are judged lines.
--   j.2  flaws by White against flaws by Black: two halves of the same games.
\echo [canaries d, f, i, j.2: flaws of engine games completed in ${CANARY_WINDOW_HOURS} h and of lichess-eval games in ${CANARY_LICHESS_WINDOW_HOURS} h]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.ply_count,
         CASE WHEN g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} THEN 1
              WHEN g.lichess_evals_at IS NOT NULL THEN 2 ELSE 0 END AS kind,
         g.white_rating IS NOT NULL AND g.black_rating IS NOT NULL AS rated_both,
         g.white_mistakes, g.white_blunders, g.black_mistakes, g.black_blunders,
         g.white_accuracy IS NULL OR g.black_accuracy IS NULL OR g.white_acpl IS NULL OR g.black_acpl IS NULL AS no_accuracy,
         g.blobs_completed_at IS NOT NULL AS blobs_done,
         g.maia_flaws_completed_at IS NOT NULL AS maia_done,
         g.facepalm_spread_completed_at IS NOT NULL AS spread_done,
         g.facepalm_pre_completed_at IS NOT NULL AS pre_done,
         g.facepalm_reply_completed_at IS NOT NULL AS reply_done,
         g.facepalm_line_completed_at IS NOT NULL AS line_done
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE NOT u.is_guest
    AND ((g.lichess_evals_at IS NULL
          AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}'))
      OR (g.lichess_evals_at IS NOT NULL
          AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours'))
), fl AS MATERIALIZED (
  SELECT g.kind, g.id, g.rated_both, g.blobs_done, g.maia_done, g.spread_done, g.pre_done, g.reply_done, g.line_done,
         f.ply, f.severity, f.tempo, f.allowed_tactic_motif, f.missed_tactic_motif, f.maia_played_prob,
         f.maia_reply_spread, f.maia_best_prob, f.maia_pre_spread, f.maia_best_reply_prob, f.material_loss,
         CASE WHEN f.missed_pv_lines IS NULL OR jsonb_typeof(f.missed_pv_lines) <> 'array' THEN 'null'
              WHEN jsonb_array_length(f.missed_pv_lines) = 0 THEN 'empty' ELSE 'line' END AS missed_blob,
         CASE WHEN f.allowed_pv_lines IS NULL OR jsonb_typeof(f.allowed_pv_lines) <> 'array' THEN 'null'
              WHEN jsonb_array_length(f.allowed_pv_lines) = 0 THEN 'empty' ELSE 'line' END AS allowed_blob,
         p0.clock_seconds IS NOT NULL AS has_clock,
         -- The line the mover missed starts at the flaw's own position (row ply); the eval of
         -- that position is on the row before. The refutation starts one position later.
         p0.pv IS NOT NULL AS missed_line,
         coalesce(array_length(string_to_array(p0.pv, ' '), 1), 0) AS missed_len,
         coalesce(abs(pm.eval_mate) <= 1, false) AS missed_mate1,
         coalesce(f.ply >= g.ply_count - 2, false) AS missed_at_end,
         p1.pv IS NOT NULL AS allowed_line,
         coalesce(array_length(string_to_array(p1.pv, ' '), 1), 0) AS allowed_len,
         coalesce(abs(p0.eval_mate) <= 1, false) AS allowed_mate1,
         coalesce(f.ply + 1 >= g.ply_count - 2, false) AS allowed_at_end
  FROM g JOIN game_flaws f ON f.user_id = g.user_id AND f.game_id = g.id
  LEFT JOIN game_positions pm ON pm.user_id = f.user_id AND pm.game_id = f.game_id AND pm.ply = f.ply - 1
  LEFT JOIN game_positions p0 ON p0.user_id = f.user_id AND p0.game_id = f.game_id AND p0.ply = f.ply
  LEFT JOIN game_positions p1 ON p1.user_id = f.user_id AND p1.game_id = f.game_id AND p1.ply = f.ply + 1
), ln AS (
  SELECT kind, missed_line AS stored, missed_len AS len, missed_mate1 AS mate1, missed_at_end AS at_end FROM fl
  UNION ALL
  SELECT kind, allowed_line, allowed_len, allowed_mate1, allowed_at_end FROM fl
), cl AS (
  SELECT kind,
         count(*) FILTER (WHERE stored AND mate1) AS mate1_lines,
         count(*) FILTER (WHERE stored AND mate1 AND len <= ${CANARY_SHORT_LINE_MAX_PLIES}) AS mate1_short,
         count(*) FILTER (WHERE stored AND NOT mate1 AND at_end) AS end_lines,
         count(*) FILTER (WHERE stored AND NOT mate1 AND at_end AND len <= ${CANARY_SHORT_LINE_MAX_PLIES}) AS end_short,
         count(*) FILTER (WHERE stored AND NOT mate1 AND NOT at_end) AS free_lines,
         count(*) FILTER (WHERE stored AND NOT mate1 AND NOT at_end AND len <= ${CANARY_SHORT_LINE_MAX_PLIES}) AS free_short
  FROM ln GROUP BY kind
), cf AS (
  SELECT kind,
         count(*) AS flaws,
         count(*) FILTER (WHERE ply % 2 = 0) AS white_flaws,
         count(*) FILTER (WHERE NOT missed_line) AS no_missed_line,
         count(*) FILTER (WHERE NOT allowed_line) AS no_allowed_line,
         count(*) FILTER (WHERE blobs_done) AS blob_flaws,
         count(*) FILTER (WHERE blobs_done AND missed_blob = 'null') AS missed_blob_null,
         count(*) FILTER (WHERE blobs_done AND allowed_blob = 'null') AS allowed_blob_null,
         count(*) FILTER (WHERE blobs_done AND missed_blob = 'empty') AS missed_blob_empty,
         count(*) FILTER (WHERE blobs_done AND allowed_blob = 'empty') AS allowed_blob_empty,
         count(*) FILTER (WHERE missed_blob = 'line') AS missed_walkable,
         count(*) FILTER (WHERE missed_blob = 'line' AND missed_tactic_motif IS NOT NULL) AS missed_tagged,
         count(*) FILTER (WHERE allowed_blob = 'line') AS allowed_walkable,
         count(*) FILTER (WHERE allowed_blob = 'line' AND allowed_tactic_motif IS NOT NULL) AS allowed_tagged,
         count(*) FILTER (WHERE has_clock) AS clock_flaws,
         count(*) FILTER (WHERE has_clock AND tempo IS NULL) AS tempo_null,
         count(*) FILTER (WHERE NOT rated_both) AS unrated_flaws,
         count(*) FILTER (WHERE rated_both AND maia_done) AS maia_flaws,
         count(*) FILTER (WHERE rated_both AND maia_done AND maia_played_prob IS NULL) AS played_prob_null,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND spread_done) AS spread_blunders,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND spread_done AND maia_reply_spread IS NULL) AS reply_spread_null,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND pre_done) AS pre_blunders,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND pre_done
                          AND (maia_best_prob IS NULL OR maia_pre_spread IS NULL)) AS pre_null,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND reply_done) AS reply_blunders,
         count(*) FILTER (WHERE severity = 2 AND rated_both AND reply_done AND maia_best_reply_prob IS NULL) AS best_reply_null,
         count(*) FILTER (WHERE severity = 2 AND line_done) AS line_blunders,
         count(*) FILTER (WHERE severity = 2 AND line_done AND material_loss IS NULL) AS material_null
  FROM fl GROUP BY kind
), pg AS (
  SELECT id,
         count(*) FILTER (WHERE severity = 1 AND ply % 2 = 0) AS white_mistakes,
         count(*) FILTER (WHERE severity = 2 AND ply % 2 = 0) AS white_blunders,
         count(*) FILTER (WHERE severity = 1 AND ply % 2 = 1) AS black_mistakes,
         count(*) FILTER (WHERE severity = 2 AND ply % 2 = 1) AS black_blunders
  FROM fl GROUP BY id
), cg AS (
  SELECT g.kind,
         count(*) AS games,
         count(*) FILTER (WHERE g.ply_count IS NULL) AS games_without_moves,
         count(*) FILTER (WHERE g.ply_count IS NOT NULL) AS games_with_moves,
         count(*) FILTER (WHERE g.ply_count IS NOT NULL
                          AND (g.white_mistakes IS NULL OR g.white_blunders IS NULL
                               OR g.black_mistakes IS NULL OR g.black_blunders IS NULL)) AS counts_null,
         count(*) FILTER (WHERE g.white_mistakes IS NOT NULL AND g.white_blunders IS NOT NULL
                          AND g.black_mistakes IS NOT NULL AND g.black_blunders IS NOT NULL) AS games_with_counts,
         count(*) FILTER (WHERE g.white_mistakes <> coalesce(pg.white_mistakes, 0)
                             OR g.white_blunders <> coalesce(pg.white_blunders, 0)
                             OR g.black_mistakes <> coalesce(pg.black_mistakes, 0)
                             OR g.black_blunders <> coalesce(pg.black_blunders, 0)) AS counts_differ,
         count(*) FILTER (WHERE g.ply_count IS NOT NULL AND g.no_accuracy) AS accuracy_null,
         count(*) FILTER (WHERE NOT g.blobs_done) AS blobs_pending,
         count(*) FILTER (WHERE NOT (g.maia_done AND g.spread_done AND g.pre_done
                                     AND g.reply_done AND g.line_done)) AS maia_pending
  FROM g LEFT JOIN pg ON pg.id = g.id
  GROUP BY g.kind
)
SELECT k.games, v.chk AS "check", coalesce(v.n, 0) AS n, coalesce(v.of, 0) AS of, round(x.value, 2) AS value,
       CASE WHEN cg.kind IS NULL THEN 'no games'
            WHEN k.kind = 1 OR (v.lo IS NULL AND v.hi IS NULL) THEN 'info'
            WHEN coalesce(v.of, 0) < v.floor THEN 'low n'
            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM (VALUES (0, 'engine'), (1, 'attempt cap'), (2, 'lichess-eval')) AS k(kind, games)
LEFT JOIN cg ON cg.kind = k.kind
LEFT JOIN cf ON cf.kind = k.kind
LEFT JOIN cl ON cl.kind = k.kind
CROSS JOIN LATERAL (VALUES
  (1, 'd short lines (<= ${CANARY_SHORT_LINE_MAX_PLIES} plies) among lines that can be longer',
      cl.free_short, cl.free_lines, ${CANARY_MIN_FLAW_ROWS}, NULL::numeric, ${CANARY_SHORT_LINE_WARN_PCT}::numeric),
  (2, 'd   not judged: short lines from a mate-in-1 position',
      cl.mate1_short, cl.mate1_lines, 0, NULL, NULL),
  (3, 'd short lines (<= ${CANARY_SHORT_LINE_MAX_PLIES} plies) on the last three rows of the game',
      cl.end_short, cl.end_lines, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_SHORT_END_LINE_WARN_PCT}),
  (4, 'f games whose mistake or blunder counts differ from their flaw rows',
      cg.counts_differ, cg.games_with_counts, 0, NULL,
      CASE WHEN k.kind = 0 THEN ${CANARY_COUNT_MISMATCH_WARN_PCT} END),
  (5, 'f games with moves whose count columns are NULL',
      cg.counts_null, cg.games_with_moves, 0, NULL, ${CANARY_NULL_COUNT_WARN_PCT}),
  (6, 'f   not judged: games without moves (count columns legitimately NULL)',
      cg.games_without_moves, cg.games, 0, NULL, NULL),
  (7, 'i games with moves without accuracy or ACPL',
      cg.accuracy_null, cg.games_with_moves, ${CANARY_MIN_GAMES}, NULL, ${CANARY_NULL_ACCURACY_WARN_PCT}),
  (8, 'i flaws without a stored line at the flaw position',
      cf.no_missed_line, cf.flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_MISSING_LINE_WARN_PCT}),
  (9, 'i flaws without a stored line after the flawed move',
      cf.no_allowed_line, cf.flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_MISSING_LINE_WARN_PCT}),
  (10, 'i games still waiting for their line blobs',
      cg.blobs_pending, cg.games, ${CANARY_MIN_GAMES}, NULL, ${CANARY_PENDING_PASS_WARN_PCT}),
  (10, 'i games still waiting for a Maia or facepalm pass',
      cg.maia_pending, cg.games, ${CANARY_MIN_GAMES}, NULL, ${CANARY_PENDING_PASS_WARN_PCT}),
  (11, 'i missed-line blob NULL (blob pass done)',
      cf.missed_blob_null, cf.blob_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_BLOB_WARN_PCT}),
  (12, 'i allowed-line blob NULL (blob pass done)',
      cf.allowed_blob_null, cf.blob_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_BLOB_WARN_PCT}),
  (13, 'i missed-line blob empty []',
      cf.missed_blob_empty, cf.blob_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_EMPTY_BLOB_WARN_PCT}),
  (14, 'i allowed-line blob empty []',
      cf.allowed_blob_empty, cf.blob_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_EMPTY_BLOB_WARN_PCT}),
  (15, 'i walkable missed lines WITH a tactic tag',
      cf.missed_tagged, cf.missed_walkable, ${CANARY_MIN_FLAW_ROWS}, ${CANARY_MISSED_TAGGED_MIN_PCT}, NULL),
  (16, 'i walkable allowed lines WITH a tactic tag',
      cf.allowed_tagged, cf.allowed_walkable, ${CANARY_MIN_FLAW_ROWS}, ${CANARY_ALLOWED_TAGGED_MIN_PCT}, NULL),
  (17, 'i tempo NULL on a flaw whose move has a clock',
      cf.tempo_null, cf.clock_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_TEMPO_WARN_PCT}),
  (18, 'i   not judged: flaws in games without a rating on both sides (no Maia values due)',
      cf.unrated_flaws, cf.flaws, 0, NULL, NULL),
  (19, 'i maia_played_prob NULL (both sides rated, Maia pass done)',
      cf.played_prob_null, cf.maia_flaws, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_MAIA_WARN_PCT}),
  (20, 'i maia_reply_spread NULL on a blunder (both sides rated, spread pass done)',
      cf.reply_spread_null, cf.spread_blunders, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_MAIA_WARN_PCT}),
  (21, 'i maia_best_prob or maia_pre_spread NULL on a blunder (both sides rated, pre pass done)',
      cf.pre_null, cf.pre_blunders, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_MAIA_WARN_PCT}),
  (22, 'i maia_best_reply_prob NULL on a blunder (both sides rated, reply pass done)',
      cf.best_reply_null, cf.reply_blunders, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_MAIA_WARN_PCT}),
  (23, 'i material_loss and material_missed NULL on a blunder (stored as a pair, line pass done)',
      cf.material_null, cf.line_blunders, ${CANARY_MIN_FLAW_ROWS}, NULL, ${CANARY_NULL_MATERIAL_WARN_PCT}),
  (24, 'j.2 flaws by White among all flaws',
      cf.white_flaws, cf.flaws, ${CANARY_MIN_FLAW_ROWS}, ${CANARY_WHITE_FLAW_SHARE_MIN_PCT}, ${CANARY_WHITE_FLAW_SHARE_MAX_PCT})
) AS v(ord, chk, n, of, floor, lo, hi)
CROSS JOIN LATERAL (SELECT 100.0 * v.n / nullif(v.of, 0) AS value) AS x
WHERE k.kind = 0 OR cg.kind IS NOT NULL
ORDER BY k.kind, v.ord, v.chk;

-- Canary g and the opening-cache lines of d and i (Phase 272): the cache's own bookkeeping
-- on rows written or confirmed in the window. A row counts a disagreement each time a
-- second game's eval for the position differed from the candidate. A misaligned write path
-- (SEED-164, Phase 220) shows as many of them at once. The comparison against lichess
-- medians stays on demand (/db-report Check C).
-- opening_position_eval has no index on written_at or confirmed_at: one parallel seq scan.
\echo [canaries g, d, i: opening-cache rows written or confirmed in ${CANARY_WINDOW_HOURS} h]
WITH c AS (
  SELECT count(*) AS touched,
         count(*) FILTER (WHERE written_at > now() - interval '${CANARY_WINDOW_HOURS} hours') AS written,
         count(*) FILTER (WHERE confirmed_at > now() - interval '${CANARY_WINDOW_HOURS} hours') AS confirmed,
         count(*) FILTER (WHERE disagreements >= 1) AS disagreed,
         count(*) FILTER (WHERE disagreements >= 2) AS disagreed_twice,
         count(*) FILTER (WHERE eval_cp IS NULL AND eval_mate IS NULL) AS no_eval,
         count(*) FILTER (WHERE best_move IS NULL) AS no_best_move,
         count(*) FILTER (WHERE pv IS NULL) AS no_line,
         count(*) FILTER (WHERE pv IS NOT NULL AND coalesce(abs(eval_mate) <= 1, false)) AS mate1_lines,
         count(*) FILTER (WHERE pv IS NOT NULL AND coalesce(abs(eval_mate) <= 1, false)
                          AND coalesce(array_length(string_to_array(pv, ' '), 1), 0) <= ${CANARY_SHORT_LINE_MAX_PLIES}) AS mate1_short,
         count(*) FILTER (WHERE pv IS NOT NULL AND NOT coalesce(abs(eval_mate) <= 1, false)) AS free_lines,
         count(*) FILTER (WHERE pv IS NOT NULL AND NOT coalesce(abs(eval_mate) <= 1, false)
                          AND coalesce(array_length(string_to_array(pv, ' '), 1), 0) <= ${CANARY_SHORT_LINE_MAX_PLIES}) AS free_short
  FROM opening_position_eval
  WHERE written_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
     OR confirmed_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
)
SELECT 'opening cache' AS rows, v.chk AS "check", v.n, v.of, round(x.value, 2) AS value,
       CASE WHEN v.lo IS NULL AND v.hi IS NULL THEN 'info'
            WHEN v.of < v.floor THEN 'low n'
            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM c
CROSS JOIN LATERAL (VALUES
  (1, 'g   not judged: rows written in the window', c.written, c.touched, 0, NULL::numeric, NULL::numeric),
  (2, 'g   not judged: rows confirmed in the window', c.confirmed, c.touched, 0, NULL, NULL),
  (3, 'g rows with a disagreement', c.disagreed, c.touched, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_CACHE_DISAGREE_WARN_PCT}),
  (4, 'g rows with two or more disagreements', c.disagreed_twice, c.touched, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_CACHE_REPEAT_DISAGREE_WARN_PCT}),
  (5, 'i rows without an eval', c.no_eval, c.touched, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_CACHE_EMPTY_WARN_PCT}),
  (6, 'i rows without a best move', c.no_best_move, c.touched, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_CACHE_EMPTY_WARN_PCT}),
  (7, 'i rows without a stored line', c.no_line, c.touched, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_CACHE_EMPTY_WARN_PCT}),
  (8, 'd short lines (<= ${CANARY_SHORT_LINE_MAX_PLIES} plies) among lines that can be longer',
      c.free_short, c.free_lines, ${CANARY_CACHE_MIN_ROWS}, NULL, ${CANARY_SHORT_LINE_WARN_PCT}),
  (9, 'd   not judged: short lines from a mate-in-1 position', c.mate1_short, c.mate1_lines, 0, NULL, NULL)
) AS v(ord, chk, n, of, floor, lo, hi)
CROSS JOIN LATERAL (SELECT 100.0 * v.n / nullif(v.of, 0) AS value) AS x
ORDER BY v.ord;

-- Canary h and the import-written lines of i (Phase 272): what the import stored for the
-- games imported in the window, one line per platform, guests included (the import code is
-- the same for them and they are close to half of the volume). Each cell is count/denominator.
--   positions   games with moves in the PGN and no game_positions row
--   ply_count   games whose ply_count is not their last ply
--   ply_gaps    games whose plies do not run 0, 1, 2, ... without a gap
--   phase, san  position rows without a phase; non-final rows without a move
--     These five are structural: one of them is a defect at any volume, so they are judged
--     below the games floor too.
--   clocks      a live time control (not unlimited, not correspondence), played in the last
--               CANARY_CLOCK_MAX_AGE_DAYS days, and no clock at all. Lichess games from
--               before April 2017 carry no clocks, hence the age limit.
--   clock_gaps  some moves with a clock and some without
--   tc_bucket   a time control and no time-control bucket
--   rating      human opponent and a rating missing (anonymous lichess opponents have none,
--               about 0.1% of lichess games)
--   eco         moves and no ECO code
--     These five are shares, judged from CANARY_IMPORT_MIN_GAMES games on. Pasted games
--     (platform pgn) have no time control, clocks or ratings to lose: their shares are
--     shown and never judged.
-- Games without moves are legitimate (aborted games): they are shown, never judged.
-- chess.com and lichess always print a line; other platforms print one when they have games.
\echo [canaries h, i: games imported in ${CANARY_WINDOW_HOURS} h, per platform (count/denominator)]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.platform, g.ply_count,
         g.pgn ~ '(^|\n)[0-9]+\.' AS pgn_has_moves,
         g.time_control_str IS NOT NULL AS has_tc,
         g.time_control_str IS NOT NULL AND g.time_control_str !~ '/'
           AND g.played_at > now() - interval '${CANARY_CLOCK_MAX_AGE_DAYS} days' AS clocks_due,
         g.time_control_bucket IS NULL AS no_bucket,
         NOT g.is_computer_game AS human,
         g.white_rating IS NULL OR g.black_rating IS NULL AS no_rating,
         g.opening_eco IS NULL AS no_eco
  FROM games g
  WHERE g.imported_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
), a AS (
  SELECT g.*, s.n_rows, s.min_ply, s.max_ply, s.clocks, s.phase_null, s.non_final_rows, s.san_null
  FROM g LEFT JOIN LATERAL (
    SELECT count(*) AS n_rows, min(gp.ply) AS min_ply, max(gp.ply) AS max_ply, count(gp.clock_seconds) AS clocks,
           count(*) FILTER (WHERE gp.phase IS NULL) AS phase_null,
           count(*) FILTER (WHERE gp.ply < gp.last_ply) AS non_final_rows,
           count(*) FILTER (WHERE gp.ply < gp.last_ply AND gp.move_san IS NULL) AS san_null
    FROM (
      SELECT p.ply, p.clock_seconds, p.phase, p.move_san, max(p.ply) OVER () AS last_ply
      FROM game_positions p WHERE p.game_id = g.id AND p.user_id = g.user_id
    ) gp
  ) s ON true
), c AS (
  SELECT platform,
         count(*) AS games,
         count(*) FILTER (WHERE NOT pgn_has_moves) AS no_moves,
         count(*) FILTER (WHERE pgn_has_moves) AS with_moves,
         count(*) FILTER (WHERE pgn_has_moves AND n_rows = 0) AS no_positions,
         count(*) FILTER (WHERE n_rows > 0) AS with_rows,
         count(*) FILTER (WHERE n_rows > 0 AND ply_count IS DISTINCT FROM max_ply) AS ply_count_off,
         count(*) FILTER (WHERE n_rows > 0 AND (min_ply <> 0 OR n_rows <> max_ply + 1)) AS ply_gaps,
         coalesce(sum(n_rows), 0) AS pos_rows,
         coalesce(sum(phase_null), 0) AS phase_null,
         coalesce(sum(non_final_rows), 0) AS non_final_rows,
         coalesce(sum(san_null), 0) AS san_null,
         count(*) FILTER (WHERE n_rows > 0 AND clocks_due) AS clock_games,
         count(*) FILTER (WHERE n_rows > 0 AND clocks_due AND clocks = 0) AS no_clocks,
         count(*) FILTER (WHERE clocks > 0) AS clocked_games,
         count(*) FILTER (WHERE clocks > 0 AND clocks < non_final_rows) AS clock_gaps,
         count(*) FILTER (WHERE has_tc) AS tc_games,
         count(*) FILTER (WHERE has_tc AND no_bucket) AS no_bucket,
         count(*) FILTER (WHERE human) AS human_games,
         count(*) FILTER (WHERE human AND no_rating) AS no_rating,
         count(*) FILTER (WHERE n_rows > 0 AND no_eco) AS no_eco
  FROM a GROUP BY platform
), w AS (
  SELECT c.*,
         concat_ws(', ',
           CASE WHEN no_positions > ${CANARY_IMPORT_STRUCTURE_WARN_COUNT} THEN 'positions' END,
           CASE WHEN ply_count_off > ${CANARY_IMPORT_STRUCTURE_WARN_COUNT} THEN 'ply_count' END,
           CASE WHEN ply_gaps > ${CANARY_IMPORT_STRUCTURE_WARN_COUNT} THEN 'ply_gaps' END,
           CASE WHEN phase_null > ${CANARY_IMPORT_STRUCTURE_WARN_COUNT} THEN 'phase' END,
           CASE WHEN san_null > ${CANARY_IMPORT_STRUCTURE_WARN_COUNT} THEN 'san' END) AS structure_warns,
         CASE WHEN platform = 'pgn' THEN '' ELSE concat_ws(', ',
           CASE WHEN 100.0 * no_clocks > ${CANARY_IMPORT_FIELD_WARN_PCT} * clock_games THEN 'clocks' END,
           CASE WHEN 100.0 * clock_gaps > ${CANARY_IMPORT_FIELD_WARN_PCT} * clocked_games THEN 'clock_gaps' END,
           CASE WHEN 100.0 * no_bucket > ${CANARY_IMPORT_FIELD_WARN_PCT} * tc_games THEN 'tc_bucket' END,
           CASE WHEN 100.0 * no_rating > ${CANARY_IMPORT_FIELD_WARN_PCT} * human_games THEN 'rating' END,
           CASE WHEN 100.0 * no_eco > ${CANARY_IMPORT_FIELD_WARN_PCT} * with_rows THEN 'eco' END) END AS field_warns
  FROM c
)
-- The verdict is the last column, so a line that warns ends in WARN like every other canary.
SELECT platform, coalesce(games, 0) AS games, coalesce(no_moves, 0) AS no_moves,
       no_positions || '/' || with_moves AS positions,
       ply_count_off || '/' || with_rows AS ply_count,
       ply_gaps || '/' || with_rows AS ply_gaps,
       phase_null || '/' || pos_rows AS phase,
       san_null || '/' || non_final_rows AS san,
       no_clocks || '/' || clock_games AS clocks,
       clock_gaps || '/' || clocked_games AS clock_gaps,
       no_bucket || '/' || tc_games AS tc_bucket,
       no_rating || '/' || human_games AS rating,
       no_eco || '/' || with_rows AS eco,
       CASE WHEN games < ${CANARY_IMPORT_MIN_GAMES} THEN structure_warns
            ELSE concat_ws(', ', nullif(structure_warns, ''), nullif(field_warns, '')) END AS warn_on,
       CASE WHEN games IS NULL THEN 'no games'
            WHEN structure_warns <> '' THEN 'WARN'
            WHEN games < ${CANARY_IMPORT_MIN_GAMES} THEN 'low n'
            WHEN field_warns <> '' THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM (VALUES ('chess.com'), ('lichess')) AS expected(platform) FULL JOIN w USING (platform)
ORDER BY games DESC NULLS LAST, platform;
