-- Data canaries of the daily health check: read-only SQL over the games that were imported
-- or analysed in the last day. Phase 271 (SEED-261202-k8r) added a, b and c; Phase 272
-- (SEED-261204-w3p) added d to j; Phase 275 (SEED-261206-c9k) added k to q, a daily slice
-- of all older games (k, l, m) and a read of every game row (n); Phase 281 added s. WARN
-- only, never FAIL.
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
-- and imported_at (canary p: best_moves_completed_at), never on blobs_completed_at (a probe on
-- it ran over two minutes).
--
-- Ply conventions the checks rely on: ply is 0-based and White moves on even plies (a game
-- that starts with Black to move therefore begins at ply 1). Row P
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
         -- '[]' before Phase 290 (jsonb), '{}' since (smallint[]): the text form reads both, because
         -- this file runs from the local main against whatever release prod is on.
         count(*) FILTER (WHERE l.blob::text IN ('[]', '{}') AND gp.pv IS NULL) AS empty_without_pv,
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
-- position rows of the day's games. Lichess-eval games have their own lines since Phase 275
-- (their evals are lichess's, read by the import; their best moves and lines are ours): the
-- same checks, a best-move line that is canary a for them (0 of 287,732 rows in 7 days),
-- and their own threshold for e, because a lichess analysis can stop before the game ends
-- (32 rows of 283,876 in 7 days, 16 in each of two games).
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
\echo [canaries e, i, j.1, j.3: position rows of engine games completed in ${CANARY_WINDOW_HOURS} h and of lichess-eval games in ${CANARY_LICHESS_WINDOW_HOURS} h]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.ply_count, g.termination::text AS termination,
         CASE g.result::text WHEN '1-0' THEN 1 WHEN '0-1' THEN -1 END AS winner_sign,
         CASE WHEN g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} THEN 1
              WHEN g.lichess_evals_at IS NOT NULL THEN 2 ELSE 0 END AS kind
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE NOT u.is_guest
    AND ((g.lichess_evals_at IS NULL
          AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}'))
      OR (g.lichess_evals_at IS NOT NULL
          AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours'))
), c AS (
  SELECT g.kind,
         count(*) AS all_rows,
         count(*) FILTER (WHERE gp.ply < g.ply_count) AS move_rows,
         count(*) FILTER (WHERE gp.ply < g.ply_count AND gp.best_move IS NULL) AS best_move_missing,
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
FROM (VALUES (0, 'engine'), (1, 'attempt cap'), (2, 'lichess-eval')) AS k(kind, games)
LEFT JOIN c ON c.kind = k.kind
CROSS JOIN LATERAL (VALUES
  (0, 'a rows before the final position without a best move',
      c.best_move_missing, c.move_rows, NULL::numeric, false, 0, NULL::numeric,
      CASE WHEN k.kind = 2 THEN ${CANARY_NULL_BEST_MOVE_WARN_PCT}::numeric END),
  (1, 'e rows before the final position without an eval',
      c.eval_missing, c.searchable_rows, NULL, false,
      CASE WHEN k.kind = 2 THEN ${CANARY_MIN_EVAL_ROWS} ELSE 0 END, NULL,
      CASE WHEN k.kind = 2 THEN ${CANARY_LICHESS_MISSING_EVAL_WARN_PCT} ELSE ${CANARY_MISSING_EVAL_WARN_PCT} END),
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
-- The best-move line is printed for lichess-eval games only: canary a reads the engine games.
WHERE (k.kind = 0 OR c.kind IS NOT NULL) AND (k.kind = 2 OR v.ord > 0)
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
--        waiting for the Maia and facepalm passes are a judged line. The games waiting for
--        the blob pass are shown, not judged: that pass draws games by lottery and trails
--        an import burst by hours while it runs at full speed. Canary r judges a stall.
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
         CASE WHEN f.missed_pv_lines IS NULL OR f.missed_pv_lines::text = 'null' THEN 'null'
              WHEN f.missed_pv_lines::text IN ('[]', '{}') THEN 'empty' ELSE 'line' END AS missed_blob,
         CASE WHEN f.allowed_pv_lines IS NULL OR f.allowed_pv_lines::text = 'null' THEN 'null'
              WHEN f.allowed_pv_lines::text IN ('[]', '{}') THEN 'empty' ELSE 'line' END AS allowed_blob,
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
  (10, 'i   not judged: games still waiting for their line blobs (canary r judges a stall)',
      cg.blobs_pending, cg.games, 0, NULL, NULL),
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
      cf.missed_tagged, cf.missed_walkable, ${CANARY_MIN_FLAW_ROWS},
      CASE WHEN k.kind = 2 THEN ${CANARY_LICHESS_MISSED_TAGGED_MIN_PCT} ELSE ${CANARY_MISSED_TAGGED_MIN_PCT} END, NULL),
  (16, 'i walkable allowed lines WITH a tactic tag',
      cf.allowed_tagged, cf.allowed_walkable, ${CANARY_MIN_FLAW_ROWS},
      CASE WHEN k.kind = 2 THEN ${CANARY_LICHESS_ALLOWED_TAGGED_MIN_PCT} ELSE ${CANARY_ALLOWED_TAGGED_MIN_PCT} END, NULL),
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

-- Canaries k, l and m (Phase 275): stored values that must agree with each other. One
-- statement over the position rows and the flaw rows of the same games.
--   k    the flaws against the stored evals. The classifier's rule is repeated here in SQL
--        (app/services/flaws_service.py, _run_all_moves_pass): the mover's expected-score
--        drop from the row before to the flaw's own row, and the mate ladder when one of
--        the two rows holds a mate score. A mistake or blunder the evals imply and no flaw
--        row, a flaw row the evals do not imply (a row without evals implies nothing), or
--        another severity: the evals were rewritten after the flaws were derived, or the
--        flaws were derived from other rows. Canary f compares the count columns with the
--        flaw rows; this is the link before it.
--   l    a mate tag against the mate score. A mate tag is set on a line that mates, so
--        the position the line starts from carries a mate score for the side to move
--        there, and the tag's depth is the mating move's index, 2 x distance - 2. The
--        score of the position after the flaw is on the flaw's own row (allowed tag), the
--        score of the flaw's position on the row before (missed tag). One other depth is
--        right: the last ply of a stored line that ended before the cap of
--        CANARY_LINE_CAP_PLIES plies, because such a line is a whole mate, found shorter
--        than the score of another search said (2 of about 2,000 tags in old games). A
--        depth taken from the last ply of a line cut at the cap (incident 21: depth 11 on
--        a 12-ply line of a mate in 7 or more) or a mate read from the wrong row
--        (incident 19) breaks it. The share of flaws that walk into a forced mate and
--        carry a mate tag is a minimum, for mate tags that go missing. The two tag lines
--        are judged for engine games only: in a lichess-eval game the score is lichess's
--        and the line is our engine's, two searches that need not agree (a whole mate line
--        on a centipawn score, a 12-ply line under a short mate score), so they print info.
--   m    the stored evals of a lichess-eval game against the eval comments of its PGN, move
--        by move: the n-th move of the movetext is row n - 1, and a move without an eval
--        comment is not judged (a PGN can lack a comment mid-game, so the n-th COMMENT is
--        not row n - 1). Our engine writing over lichess evals while lichess_evals_at stays
--        set (incident 16) breaks it. The import clamps both values since 2026-04-30 and
--        older rows hold the raw value, so both sides are clamped here. A PGN that gives no
--        eval at all, an eval that is not a number, or another number of moves than the game
--        has, is counted on its own line: there the comparison cannot be trusted (0 of 4,015
--        games in 7 days).
-- Populations: the games of the day as in the other blocks, and one in CANARY_SAMPLE_MODULUS
-- of all analysed games, a different slice every day ("older"). Every other window keys on
-- a completion stamp, so a repair script, a retag or the tier-4 lottery writing to an old
-- game is read by no other canary. The sample is not a sweep: it sees damage that is
-- frequent, not a single game. Its k lines are shown and the share of games is judged,
-- because old games hold known leftovers (.planning/DATA-GAPS.md); its l lines get a small
-- tolerance for the same reason (#27). An old game is read
-- cold, 4.6 ms a game on prod: at one in 500 that is about ten seconds a day.
-- The mate motif ids are TacticMotifInt's mate family (app/services/tactic_detector.py,
-- MATE_MOTIFS). tests/test_health_canaries_consistency.py holds them and the classifier
-- constants against the Python code.
\echo [canaries k, l, m: flaws against evals, mate tags against mate scores, lichess evals against the PGN: games of ${CANARY_WINDOW_HOURS} h and one in ${CANARY_SAMPLE_MODULUS} older games]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id,
         CASE WHEN g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} THEN 1
              WHEN g.lichess_evals_at IS NULL
                   AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}') THEN 0
              WHEN g.lichess_evals_at IS NOT NULL
                   AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours' THEN 2
              WHEN g.lichess_evals_at IS NULL THEN 3
              ELSE 4 END AS kind,
         -- The PGN is carried for lichess-eval games only: no other game has an m line.
         g.ply_count, CASE WHEN g.lichess_evals_at IS NOT NULL THEN g.pgn END AS pgn
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE NOT u.is_guest
    AND ((g.lichess_evals_at IS NULL
          AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}'))
      OR (g.lichess_evals_at IS NOT NULL
          AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours')
      OR (g.full_evals_completed_at IS NOT NULL
          AND g.id % ${CANARY_SAMPLE_MODULUS} = (current_date - date '2026-01-01') % ${CANARY_SAMPLE_MODULUS}))
), pg AS (
  -- One row per game. Everything is done game by game: the primary keys return a game's
  -- position rows and flaw rows in ply order, so nothing is sorted or hashed across games
  -- (as one statement over all rows this took two sorts on disk).
  SELECT g.kind, g.id, a.*
  FROM g CROSS JOIN LATERAL (
    SELECT count(*) FILTER (WHERE j.implied) AS implied,
           count(*) FILTER (WHERE j.implied AND NOT j.stored) AS not_stored,
           count(*) FILTER (WHERE j.stored) AS stored,
           count(*) FILTER (WHERE j.stored AND NOT j.implied) AS not_implied,
           count(*) FILTER (WHERE j.stored AND j.implied) AS matched,
           count(*) FILTER (WHERE j.stored AND j.implied AND j.severity <> j.expect) AS other_severity,
           count(*) FILTER (WHERE j.allowed_mate_tag) AS allowed_mate_tags,
           count(*) FILTER (WHERE j.allowed_mate_tag AND NOT j.allowed_mate_fits) AS allowed_mate_off,
           count(*) FILTER (WHERE j.missed_mate_tag) AS missed_mate_tags,
           count(*) FILTER (WHERE j.missed_mate_tag AND NOT j.missed_mate_fits) AS missed_mate_off,
           count(*) FILTER (WHERE j.stored AND j.mated) AS mate_flaws,
           count(*) FILTER (WHERE j.stored AND j.mated AND j.allowed_mate_tag) AS mate_flaws_tagged
    FROM (
      -- One row per position row and per flaw row: a flaw without a position row stays in.
      SELECT fl.ply IS NOT NULL AS stored, fl.severity, d.expect,
             coalesce(d.expect >= 1, false) AS implied,
             coalesce(fl.allowed_mate_tag, false) AS allowed_mate_tag,
             -- The line lengths are read for mate tags only (the CASE keeps the split lazy).
             CASE WHEN fl.allowed_mate_tag THEN coalesce(
               d.s * d.mt < 0
               AND (fl.allowed_depth = 2 * abs(d.mt) - 2
                    OR (fl.allowed_depth = array_length(string_to_array(d.next_pv, ' '), 1) - 1
                        AND array_length(string_to_array(d.next_pv, ' '), 1) < ${CANARY_LINE_CAP_PLIES})),
               false) END AS allowed_mate_fits,
             coalesce(fl.missed_mate_tag, false) AS missed_mate_tag,
             CASE WHEN fl.missed_mate_tag THEN coalesce(
               d.s * d.pmt > 0
               AND (fl.missed_depth = 2 * abs(d.pmt) - 2
                    OR (fl.missed_depth = array_length(string_to_array(d.pv, ' '), 1) - 1
                        AND array_length(string_to_array(d.pv, ' '), 1) < ${CANARY_LINE_CAP_PLIES})),
               false) END AS missed_mate_fits,
             coalesce(d.s * d.mt < 0, false) AS mated
      FROM (
        -- expect: 2 blunder, 1 mistake, 0 neither, NULL when one of the two rows has no eval.
        SELECT p.ply, p.s, p.mt, p.pmt, p.pv, p.next_pv,
               CASE WHEN (p.cp IS NULL AND p.mt IS NULL) OR (p.pcp IS NULL AND p.pmt IS NULL) THEN NULL
                    WHEN p.pmt IS NULL AND p.mt IS NULL THEN
                      CASE WHEN x.es_drop >= ${CANARY_FLAW_BLUNDER_DROP} THEN 2
                           WHEN x.es_drop >= ${CANARY_FLAW_MISTAKE_DROP} THEN 1 ELSE 0 END
                    WHEN p.pmt IS NULL AND p.s * p.mt < 0 THEN
                      CASE WHEN p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_DECIDED_CP} THEN 0
                           WHEN p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 1 ELSE 2 END
                    WHEN p.s * p.pmt > 0 AND (p.mt IS NULL OR p.s * p.mt < 0) THEN
                      CASE WHEN p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_DECIDED_CP} THEN 0
                           WHEN p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 1 ELSE 2 END
                    ELSE 0 END AS expect
        FROM (
          -- s is the mover's sign (White moves on even plies). The row before counts only
          -- when it is the ply before: after a gap in the plies nothing is implied.
          SELECT r.ply, r.cp, r.mt, r.pv,
                 CASE WHEN r.ply % 2 = 0 THEN 1 ELSE -1 END AS s,
                 CASE WHEN r.prev_ply = r.ply - 1 THEN r.prev_cp END AS pcp,
                 CASE WHEN r.prev_ply = r.ply - 1 THEN r.prev_mt END AS pmt,
                 CASE WHEN r.next_ply = r.ply + 1 THEN r.next_pv END AS next_pv
          FROM (
            SELECT gp.ply, gp.eval_cp AS cp, gp.eval_mate AS mt, gp.pv,
                   lag(gp.ply) OVER w AS prev_ply, lag(gp.eval_cp) OVER w AS prev_cp,
                   lag(gp.eval_mate) OVER w AS prev_mt,
                   lead(gp.ply) OVER w AS next_ply, lead(gp.pv) OVER w AS next_pv
            FROM game_positions gp
            WHERE gp.user_id = g.user_id AND gp.game_id = g.id
            WINDOW w AS (ORDER BY gp.ply)
          ) r
        ) p
        CROSS JOIN LATERAL (
          SELECT 1 / (1 + exp(-${CANARY_FLAW_ES_K}::float8 * p.s * p.pcp))
               - 1 / (1 + exp(-${CANARY_FLAW_ES_K}::float8 * p.s * p.cp)) AS es_drop
        ) x
      ) d
      FULL JOIN (
        SELECT f.ply, f.severity,
               f.allowed_tactic_motif IN (7, 8, 18, 19, 20, 21, 22, 23, 24) AS allowed_mate_tag,
               f.allowed_tactic_depth AS allowed_depth,
               f.missed_tactic_motif IN (7, 8, 18, 19, 20, 21, 22, 23, 24) AS missed_mate_tag,
               f.missed_tactic_depth AS missed_depth
        FROM game_flaws f
        WHERE f.user_id = g.user_id AND f.game_id = g.id
      ) fl ON fl.ply = d.ply
    ) j
  ) a
), ck AS (
  SELECT kind,
         count(*) AS games,
         count(*) FILTER (WHERE not_stored > 0 OR not_implied > 0 OR other_severity > 0) AS games_off,
         sum(implied) AS implied, sum(not_stored) AS not_stored,
         sum(stored) AS stored, sum(not_implied) AS not_implied,
         sum(matched) AS matched, sum(other_severity) AS other_severity,
         sum(allowed_mate_tags) AS allowed_mate_tags, sum(allowed_mate_off) AS allowed_mate_off,
         sum(missed_mate_tags) AS missed_mate_tags, sum(missed_mate_off) AS missed_mate_off,
         sum(mate_flaws) AS mate_flaws, sum(mate_flaws_tagged) AS mate_flaws_tagged
  FROM pg GROUP BY kind
), mg AS (
  -- The movetext (everything after the last header line) split at its blanks. A token that
  -- starts like a move is a move, and the token after an eval marker is that move's eval:
  -- the n-th move is row n - 1. No regular expression runs over the PGN (one that matched
  -- move by move took 9 ms a game on prod, this takes 0.8 ms).
  -- A PGN without any eval marker gives no row below, so its move count stays NULL and
  -- it is unparsed like one with another number of moves.
  SELECT g.kind, g.id, a.pgn_evals, a.differ,
         a.moves IS DISTINCT FROM g.ply_count OR a.unread > 0 AS unparsed
  FROM g CROSS JOIN LATERAL (
    SELECT max(e.moves_in_all) AS moves, count(e.v) AS pgn_evals,
           count(*) FILTER (WHERE e.v IS NULL) AS unread,
           count(*) FILTER (WHERE e.v IS NOT NULL AND NOT CASE
             -- greatest and least skip a NULL, so a missing stored value would read as the
             -- clamp value: it is ruled out first.
             WHEN left(e.v, 1) = '#'
             THEN gp.eval_cp IS NULL AND gp.eval_mate IS NOT NULL
                  AND greatest(-${CANARY_PGN_EVAL_MATE_CLAMP}, least(${CANARY_PGN_EVAL_MATE_CLAMP}, gp.eval_mate)) =
                      greatest(-${CANARY_PGN_EVAL_MATE_CLAMP}, least(${CANARY_PGN_EVAL_MATE_CLAMP}, round(substr(e.v, 2)::numeric)))::int
             ELSE gp.eval_mate IS NULL AND gp.eval_cp IS NOT NULL
                  AND greatest(-${CANARY_PGN_EVAL_CP_CLAMP}, least(${CANARY_PGN_EVAL_CP_CLAMP}, gp.eval_cp)) =
                      greatest(-${CANARY_PGN_EVAL_CP_CLAMP}, least(${CANARY_PGN_EVAL_CP_CLAMP}, round(e.v::numeric * 100)))::int
             END) AS differ
    FROM (
      -- One row per eval marker: the number of moves up to it, and its value (NULL when
      -- the token after the marker is not a number, counted as unread).
      SELECT w.moves, w.moves_in_all, substring(w.tok from '^#?[+-]?[0-9]+[.]?[0-9]*') AS v
      FROM (
        SELECT t.tok, lag(t.tok) OVER o = '[%eval' AS is_eval,
               count(*) FILTER (WHERE t.tok <> '' AND position(left(t.tok, 1) in 'abcdefghNBRQKO') > 0) OVER o AS moves,
               count(*) FILTER (WHERE t.tok <> '' AND position(left(t.tok, 1) in 'abcdefghNBRQKO') > 0) OVER () AS moves_in_all
        FROM string_to_table(translate(split_part(g.pgn, '"]' || chr(10), -1), chr(10) || chr(13), '  '), ' ') WITH ORDINALITY AS t(tok, ord)
        WINDOW o AS (ORDER BY t.ord)
      ) w
      WHERE w.is_eval
    ) e
    LEFT JOIN game_positions gp ON gp.user_id = g.user_id AND gp.game_id = g.id AND gp.ply = e.moves - 1
  ) a
  WHERE g.pgn IS NOT NULL
), cm AS (
  SELECT kind, count(*) AS pgn_games, count(*) FILTER (WHERE differ > 0) AS pgn_games_off,
         count(*) FILTER (WHERE unparsed) AS pgn_games_unparsed,
         sum(pgn_evals) AS pgn_evals, sum(differ) AS pgn_differ
  FROM mg GROUP BY kind
)
SELECT k.games, v.chk AS "check", coalesce(v.n, 0) AS n, coalesce(v.of, 0) AS of, round(x.value, 2) AS value,
       CASE WHEN ck.kind IS NULL THEN 'no games'
            WHEN k.kind = 1 OR (v.lo IS NULL AND v.hi IS NULL) THEN 'info'
            WHEN coalesce(v.of, 0) < v.floor THEN 'low n'
            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),
             (3, 'older engine', true, false), (4, 'older lichess-eval', true, true)) AS k(kind, games, older, lichess)
LEFT JOIN ck ON ck.kind = k.kind
LEFT JOIN cm ON cm.kind = k.kind
CROSS JOIN LATERAL (VALUES
  (1, 'k flaws the stored evals imply and no flaw row', false,
      ck.not_stored, ck.implied, 0, NULL::numeric,
      CASE WHEN NOT k.older THEN ${CANARY_FLAW_EVAL_MISMATCH_WARN_PCT}::numeric END),
  (2, 'k flaw rows the stored evals do not imply', false,
      ck.not_implied, ck.stored, 0, NULL,
      CASE WHEN NOT k.older THEN ${CANARY_FLAW_EVAL_MISMATCH_WARN_PCT} END),
  (3, 'k flaw rows with another severity than the stored evals imply', false,
      ck.other_severity, ck.matched, 0, NULL,
      CASE WHEN NOT k.older THEN ${CANARY_FLAW_EVAL_MISMATCH_WARN_PCT} END),
  (4, 'k games with one of the three', false,
      ck.games_off, ck.games, ${CANARY_MIN_GAMES}, NULL,
      CASE WHEN k.older THEN ${CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT} END),
  (5, 'l allowed mate tags without the mate score or the depth it gives', false,
      ck.allowed_mate_off, ck.allowed_mate_tags, 0, NULL,
      CASE WHEN k.lichess THEN NULL WHEN k.older THEN ${CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT}
           ELSE ${CANARY_MATE_TAG_MISMATCH_WARN_PCT} END),
  (6, 'l missed mate tags without the mate score or the depth it gives', false,
      ck.missed_mate_off, ck.missed_mate_tags, 0, NULL,
      CASE WHEN k.lichess THEN NULL WHEN k.older THEN ${CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT}
           ELSE ${CANARY_MATE_TAG_MISMATCH_WARN_PCT} END),
  (7, 'l flaws that walk into a forced mate WITH a mate tag', false,
      ck.mate_flaws_tagged, ck.mate_flaws, ${CANARY_MIN_RESULT_GAMES}, ${CANARY_MATE_TAGGED_MIN_PCT}, NULL),
  (8, 'm PGN evals that differ from the stored eval', true,
      cm.pgn_differ, cm.pgn_evals, 0, NULL, ${CANARY_PGN_EVAL_MISMATCH_WARN_PCT}),
  (9, 'm   not judged: games with such an eval', true,
      cm.pgn_games_off, cm.pgn_games, 0, NULL, NULL),
  (10, 'm games whose PGN gives no eval or another number of moves than the game has', true,
      cm.pgn_games_unparsed, cm.pgn_games, 0, NULL, ${CANARY_PGN_EVAL_MISMATCH_WARN_PCT})
) AS v(ord, chk, pgn_line, n, of, floor, lo, hi)
CROSS JOIN LATERAL (SELECT 100.0 * v.n / nullif(v.of, 0) AS value) AS x
WHERE (k.kind = 0 OR ck.kind IS NOT NULL) AND (k.lichess OR NOT v.pgn_line)
ORDER BY k.kind, v.ord;

-- Canaries n, o and p (Phase 275): game rows. Scans of games; child rows are read only for
-- the few games the first three n lines are about.
--   n    columns of a game row that cannot go together, read on EVERY game, not only on the
--        day's. All read 0 of 1,171,919 games on 2026-12-06, so one case is a finding.
--        Results without evals: a stamp of a pass that runs after the full-eval pass, or
--        accuracy, ACPL or flaw counts (incident 17: the platform's values in our columns),
--        on a game that has no full-eval stamp AND whose position rows hold no evals. The
--        stamp alone does not say that: a game waiting for another round of analysis keeps
--        the results of the round before (an analysis that left holes and is retried, a
--        game the daily resweep re-armed, a lichess import that waits for our lines and
--        carries lichess's own counts). Those have evals on their rows and are shown on a
--        line that is not judged. "No evals" is fewer than CANARY_ANALYSED_MIN_EVAL_PCT
--        percent of the rows before the final-position eval, so the handful of entry evals
--        of a game the full pass never reached do not count as an analysis. A round that
--        failed on more plies than that leaves a game on a judged line until its next
--        round: the Maia stamps are written whatever the coverage.
--        Other lines: the full-eval stamp without the entry-eval stamp, a time-control
--        bucket the duration rule does not give (app/services/normalization.py,
--        parse_time_control), a lichess-eval stamp on a game from another platform, and a
--        checkmate with a drawn result among the games a platform sent (a pasted PGN and
--        a bot game take their result from a header the client writes).
--   o    a lichess game imported in the window whose PGN has an eval comment and no
--        lichess-eval stamp (incident 6: the stamp was never set at import, so such games
--        were analysed again by our engine). Old games are not read: the incident-16 repair
--        took the stamp off 3,586 of them on purpose.
--   p    the best-move table, for games stamped by that pass in the window. Shown, not
--        judged yet. A stamped game without a row is a short game (7 days to 2026-12-06:
--        907 of 31,956 games, median 13 plies against 61), so a few percent are expected.
--   r    the blob pass (tier 4) has stopped: games of non-guest users (the pass never draws
--        a guest's game) have waited for their line blobs for more than
--        CANARY_BLOB_STALL_HOURS, and the pass stamped fewer than CANARY_BLOB_STALL_MIN_STAMPS
--        games in that time. The pass draws games by lottery, so after an import burst
--        games wait for hours while it runs at full speed; how many wait says nothing,
--        whether it moves does. With nothing waiting that long the line reads "no games".
--        A second line shows the pass's progress: games stamped in that time against all
--        games waiting.
\echo [canaries n, o, p, r: game rows of all games, lichess games imported in ${CANARY_WINDOW_HOURS} h, best-move rows of games stamped in ${CANARY_WINDOW_HOURS} h, blob pass progress in ${CANARY_BLOB_STALL_HOURS} h]
WITH c AS (
  SELECT count(*) AS games,
         count(*) FILTER (WHERE g.full_evals_completed_at IS NOT NULL AND g.evals_completed_at IS NULL) AS no_entry_stamp,
         count(*) FILTER (WHERE g.full_evals_completed_at IS NULL) AS unstamped,
         count(g.time_control_seconds) AS timed,
         count(*) FILTER (WHERE g.time_control_seconds IS NOT NULL AND g.time_control_bucket::text IS DISTINCT FROM
           CASE WHEN g.time_control_seconds < ${CANARY_TC_BULLET_BELOW_S} THEN 'bullet'
                WHEN g.time_control_seconds < ${CANARY_TC_BLITZ_BELOW_S} THEN 'blitz'
                WHEN g.time_control_seconds <= ${CANARY_TC_RAPID_UP_TO_S} THEN 'rapid'
                ELSE 'classical' END) AS bucket_off,
         count(g.lichess_evals_at) AS lichess_eval,
         count(*) FILTER (WHERE g.lichess_evals_at IS NOT NULL AND g.platform::text <> 'lichess') AS lichess_eval_elsewhere,
         count(*) FILTER (WHERE g.termination::text = 'checkmate' AND g.platform::text IN ('chess.com', 'lichess')) AS checkmates,
         count(*) FILTER (WHERE g.termination::text = 'checkmate' AND g.platform::text IN ('chess.com', 'lichess')
                          AND g.result::text = '1/2-1/2') AS drawn_checkmates,
         -- The PGN is read for the lichess games imported in the window only.
         count(*) FILTER (WHERE CASE WHEN g.platform::text = 'lichess' AND g.imported_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
                                     THEN position('[%eval ' in g.pgn) > 0 END) AS pgn_eval_games,
         count(*) FILTER (WHERE CASE WHEN g.platform::text = 'lichess' AND g.imported_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
                                          AND g.lichess_evals_at IS NULL
                                     THEN position('[%eval ' in g.pgn) > 0 END) AS pgn_eval_unstamped
  FROM games g
), w AS (
  -- Games without the full-eval stamp that hold a result of the analysis, each with the
  -- share of its rows that hold an eval. A few games on a quiet morning, the queue on a busy one.
  SELECT count(*) FILTER (WHERE r.has_evals) AS waiting_with_results,
         count(*) FILTER (WHERE NOT r.has_evals AND g.later_stamp) AS later_stamp,
         count(*) FILTER (WHERE NOT r.has_evals AND g.accuracy) AS leaked_accuracy,
         count(*) FILTER (WHERE NOT r.has_evals AND g.counts) AS leaked_counts
  FROM (
    SELECT g.id, g.user_id, g.ply_count,
           g.full_pv_completed_at IS NOT NULL OR g.best_moves_completed_at IS NOT NULL
             OR g.blobs_completed_at IS NOT NULL OR g.maia_flaws_completed_at IS NOT NULL
             OR g.facepalm_spread_completed_at IS NOT NULL OR g.facepalm_line_completed_at IS NOT NULL
             OR g.facepalm_pre_completed_at IS NOT NULL OR g.facepalm_reply_completed_at IS NOT NULL AS later_stamp,
           g.white_accuracy IS NOT NULL OR g.black_accuracy IS NOT NULL
             OR g.white_acpl IS NOT NULL OR g.black_acpl IS NOT NULL AS accuracy,
           g.white_mistakes IS NOT NULL OR g.white_blunders IS NOT NULL
             OR g.black_mistakes IS NOT NULL OR g.black_blunders IS NOT NULL AS counts
    FROM games g
    WHERE g.full_evals_completed_at IS NULL
  ) g
  CROSS JOIN LATERAL (
    SELECT count(*) > 0 AND 100 * count(*) FILTER (WHERE gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL)
                            >= ${CANARY_ANALYSED_MIN_EVAL_PCT} * count(*) AS has_evals
    FROM game_positions gp
    WHERE gp.user_id = g.user_id AND gp.game_id = g.id AND gp.ply < g.ply_count - 1
  ) r
  WHERE g.later_stamp OR g.accuracy OR g.counts
), b AS (
  SELECT count(*) AS stamped, count(*) FILTER (WHERE r.n_rows = 0) AS without_rows,
         coalesce(sum(r.n_rows), 0) AS bm_rows, coalesce(sum(r.impossible), 0) AS impossible
  FROM games g CROSS JOIN LATERAL (
    SELECT count(*) AS n_rows,
           count(*) FILTER (WHERE (m.best_cp IS NULL AND m.best_mate IS NULL)
                               OR (m.best_cp IS NOT NULL AND m.best_mate IS NOT NULL)
                               OR m.ply >= g.ply_count OR m.maia_prob < 0 OR m.maia_prob > 1) AS impossible
    FROM game_best_moves m WHERE m.game_id = g.id
  ) r
  WHERE g.best_moves_completed_at > now() - interval '${CANARY_WINDOW_HOURS} hours'
), bl AS (
  -- The predicate of the pass's own draw (app/services/eval_queue_service.py,
  -- _claim_tier4_blob), guests left out as the draw does.
  SELECT count(*) FILTER (WHERE g.full_evals_completed_at IS NOT NULL AND g.blobs_completed_at IS NULL) AS waiting,
         count(*) FILTER (WHERE g.blobs_completed_at IS NULL
                          AND g.full_evals_completed_at < now() - interval '${CANARY_BLOB_STALL_HOURS} hours') AS waiting_long,
         count(*) FILTER (WHERE g.blobs_completed_at > now() - interval '${CANARY_BLOB_STALL_HOURS} hours') AS stamped
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE NOT u.is_guest
)
SELECT v.games, v.chk AS "check", coalesce(v.n, 0) AS n, coalesce(v.of, 0) AS of, round(x.value, 2) AS value,
       CASE WHEN coalesce(v.of, 0) = 0 THEN 'no games'
            WHEN v.hi IS NULL THEN 'info'
            WHEN x.value > v.hi THEN 'WARN'
            ELSE 'ok' END AS verdict
FROM c CROSS JOIN w CROSS JOIN b CROSS JOIN bl
CROSS JOIN LATERAL (VALUES
  (1, 'all games', 'n a stamp of a later pass on a game without the full-eval stamp and without evals',
      w.later_stamp, c.unstamped, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}::numeric),
  (2, 'all games', 'n accuracy or ACPL on a game without the full-eval stamp and without evals',
      w.leaked_accuracy, c.unstamped, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (3, 'all games', 'n mistake or blunder counts on a game without the full-eval stamp and without evals',
      w.leaked_counts, c.unstamped, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (4, 'all games', 'n   not judged: games without the full-eval stamp that keep results and have evals (waiting for another round)',
      w.waiting_with_results, c.unstamped, NULL),
  (5, 'all games', 'n the full-eval stamp without the entry-eval stamp',
      c.no_entry_stamp, c.games - c.unstamped, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (6, 'all games', 'n time-control bucket the duration rule does not give',
      c.bucket_off, c.timed, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (7, 'all games', 'n lichess-eval stamp on a game from another platform',
      c.lichess_eval_elsewhere, c.lichess_eval, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (8, 'all games', 'n checkmate with a drawn result, games from chess.com and lichess',
      c.drawn_checkmates, c.checkmates, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (9, 'lichess imports', 'o games with an eval in the PGN and no lichess-eval stamp',
      c.pgn_eval_unstamped, c.pgn_eval_games, ${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT}),
  (10, 'best-move pass', 'p   not judged: stamped games without a best-move row',
      b.without_rows, b.stamped, NULL),
  (11, 'best-move pass', 'p   not judged: best-move rows that cannot be (no eval, cp and mate, ply beyond the game, probability outside 0 to 1)',
      b.impossible, b.bm_rows, NULL),
  (12, 'blob pass', 'r games waiting for line blobs for more than ${CANARY_BLOB_STALL_HOURS} h while the pass stamped fewer than ${CANARY_BLOB_STALL_MIN_STAMPS} games in that time',
      CASE WHEN bl.stamped < ${CANARY_BLOB_STALL_MIN_STAMPS} THEN bl.waiting_long ELSE 0 END, bl.waiting_long, ${CANARY_IMPOSSIBLE_GAME_WARN_PCT}),
  (13, 'blob pass', 'r   not judged: games stamped in the last ${CANARY_BLOB_STALL_HOURS} h (n), against all games waiting for line blobs (of)',
      bl.stamped, bl.waiting, NULL)
) AS v(ord, games, chk, n, of, hi)
CROSS JOIN LATERAL (SELECT 100.0 * v.n / nullif(v.of, 0) AS value) AS x
ORDER BY v.ord;

-- Canary q (Phase 275): the endgame counterpart of canary c, shown and not judged yet. An
-- endgame span starts on the first row of a new endgame class. A flaw rate at that row far
-- below the rows after it would mean the lease skips its eval, as it did at the middlegame
-- entry (incident 20, defect 2). The plies BEFORE the entry are no comparison: the trade
-- that starts the span and the move that allowed it are flaws far more or far less often
-- for chess reasons (393 and 133 against 200 at the entry, 227 and 218 after it). An
-- entry on the first row of a game is left out (no move entered it), and so is one with
-- fewer than two moves after it.
\echo [canary q: endgame-span entries of engine games completed in ${CANARY_WINDOW_HOURS} h, flaws at the entry and on the two plies after it]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.ply_count
  FROM games g JOIN users u ON u.id = g.user_id
  WHERE g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}')
    AND g.lichess_evals_at IS NULL AND NOT u.is_guest AND g.full_eval_attempts < ${CANARY_CAP_ATTEMPTS}
), e AS (
  SELECT g.id, g.user_id, r.ply
  FROM g CROSS JOIN LATERAL (
    SELECT gp.ply, gp.endgame_class, lag(gp.endgame_class) OVER w AS prev_class, lag(gp.ply) OVER w AS prev_ply
    FROM game_positions gp WHERE gp.user_id = g.user_id AND gp.game_id = g.id
    WINDOW w AS (ORDER BY gp.ply)
  ) r
  WHERE r.endgame_class IS NOT NULL AND r.prev_ply IS NOT NULL AND r.prev_class IS DISTINCT FROM r.endgame_class
    -- Two more moves must follow the entry, or the plies after it could not hold a flaw.
    AND r.ply <= g.ply_count - 3
), c AS (
  SELECT count(*) AS entries,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.ply)) AS flaw_at,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.ply + 1)) AS flaw_after,
         count(*) FILTER (WHERE EXISTS (SELECT 1 FROM game_flaws f WHERE f.user_id = e.user_id AND f.game_id = e.id AND f.ply = e.ply + 2)) AS flaw_two_after
  FROM e
)
SELECT 'engine' AS games, v.chk AS "check", v.n, c.entries AS of,
       round(100.0 * v.n / nullif(c.entries, 0), 2) AS value,
       CASE WHEN c.entries = 0 THEN 'no games' ELSE 'info' END AS verdict
FROM c CROSS JOIN LATERAL (VALUES
  (1, 'q   not judged: endgame-span entries with a flaw at the entry ply', c.flaw_at),
  (2, 'q   not judged: endgame-span entries with a flaw one ply after', c.flaw_after),
  (3, 'q   not judged: endgame-span entries with a flaw two plies after', c.flaw_two_after)
) AS v(ord, chk, n)
ORDER BY v.ord;

-- Canary s (Phase 281, SEED-261202-e4n): the entry-eval layout before Phase 281 coming
-- back. Until then the import-time entry pass stored the eval of entry position P on row P;
-- every other writer stores it on row P-1 (after the move). Read on every engine game
-- without the full-eval stamp (the entry pass's games), at the middlegame entry: row P
-- holds an eval, row P-1 none, and row P+1 has no best move. The last condition leaves out
-- a full-pass round that left a hole: it resolved position P+1 (a best move on row P+1,
-- its eval on row P) but not P. An entry on the first row has no row before it and is not
-- read. Before the Phase 281 row move this read about 32,000 of 36,000 prod games; after
-- it 0 (scripts/move_entry_eval_rows.py; its second run catches rows the old code wrote
-- during the deploy).
\echo [canary s: middlegame-entry evals on the entry row, engine games without the full-eval stamp]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id
  FROM games g
  WHERE g.full_evals_completed_at IS NULL AND g.lichess_evals_at IS NULL
), e AS MATERIALIZED (
  SELECT g.id, g.user_id,
         (SELECT min(gp.ply) FROM game_positions gp
          WHERE gp.user_id = g.user_id AND gp.game_id = g.id AND gp.phase = 1) AS entry_ply
  FROM g
), c AS (
  SELECT count(*) AS games,
         count(*) FILTER (WHERE (p.eval_cp IS NOT NULL OR p.eval_mate IS NOT NULL)
                            AND b.eval_cp IS NULL AND b.eval_mate IS NULL
                            AND a.best_move IS NULL) AS old_layout
  FROM e
  LEFT JOIN game_positions p ON p.user_id = e.user_id AND p.game_id = e.id AND p.ply = e.entry_ply
  LEFT JOIN game_positions b ON b.user_id = e.user_id AND b.game_id = e.id AND b.ply = e.entry_ply - 1
  LEFT JOIN game_positions a ON a.user_id = e.user_id AND a.game_id = e.id AND a.ply = e.entry_ply + 1
  -- b is missing when the middlegame begins at the start position: nothing holds that eval.
  WHERE e.entry_ply >= 1 AND b.ply IS NOT NULL
)
SELECT 'engine, no full-eval stamp' AS games,
       's middlegame-entry eval on the entry row and none on the row before' AS "check",
       c.old_layout AS n, c.games AS of,
       round(100.0 * c.old_layout / nullif(c.games, 0), 2) AS value,
       CASE WHEN c.games = 0 THEN 'no games'
            WHEN c.old_layout > ${CANARY_OLD_ENTRY_LAYOUT_WARN_COUNT} THEN 'WARN' ELSE 'ok' END AS verdict
FROM c;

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
--   ply_gaps    games whose plies do not run 0, 1, 2, ... without a gap (1, 2, 3, ... when
--               the start position has Black to move)
--   phase, san  position rows without a phase; non-final rows without a move
--     These five are structural: one of them is a defect at any volume, so they are judged
--     below the games floor too.
--   clocks      a live time control (not unlimited, not correspondence), played in the last
--               CANARY_CLOCK_MAX_AGE_DAYS days, and no clock at all. Lichess games from
--               before April 2017 carry no clocks, hence the age limit.
--   clock_gaps  some moves with a clock and some without
--   tc_bucket   a time control and no time-control bucket
--   rating      human opponent and a rating missing. A lichess player without an account has
--               none: a game whose PGN names each unrated side "Anonymous" is left out. The
--               PGN decides, not our empty username, which a parser fault would leave too.
--   eco         moves and no ECO code
--     These five are shares, judged from CANARY_IMPORT_MIN_GAMES games on. Pasted games
--     (platform pgn) have no time control, clocks or ratings to lose: their shares are
--     shown and never judged.
-- Games without moves are legitimate (aborted games): they are shown, never judged.
-- chess.com and lichess always print a line; other platforms print one when they have games.
\echo [canaries h, i: games imported in ${CANARY_WINDOW_HOURS} h, per platform (count/denominator)]
WITH g AS MATERIALIZED (
  SELECT g.id, g.user_id, g.platform, g.ply_count,
         -- The ply of the first move: an even ply is White's (app/services/ply_numbering.py).
         CASE WHEN split_part(g.initial_fen, ' ', 2) = 'b' THEN 1 ELSE 0 END AS first_ply,
         g.pgn ~ '(^|\n)[0-9]+\.' AS pgn_has_moves,
         g.time_control_str IS NOT NULL AS has_tc,
         g.time_control_str IS NOT NULL AND g.time_control_str !~ '/'
           AND g.played_at > now() - interval '${CANARY_CLOCK_MAX_AGE_DAYS} days' AS clocks_due,
         g.time_control_bucket IS NULL AS no_bucket,
         NOT g.is_computer_game
           AND NOT (g.platform = 'lichess'
                    AND (g.white_rating IS NULL OR g.black_rating IS NULL)
                    AND (g.white_rating IS NOT NULL OR g.pgn LIKE '%[White "Anonymous"]%')
                    AND (g.black_rating IS NOT NULL OR g.pgn LIKE '%[Black "Anonymous"]%')) AS rating_due,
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
         count(*) FILTER (WHERE n_rows > 0 AND (min_ply <> first_ply OR n_rows <> max_ply - first_ply + 1)) AS ply_gaps,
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
         count(*) FILTER (WHERE rating_due) AS rating_games,
         count(*) FILTER (WHERE rating_due AND no_rating) AS no_rating,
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
           CASE WHEN 100.0 * no_rating > ${CANARY_IMPORT_FIELD_WARN_PCT} * rating_games THEN 'rating' END,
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
       no_rating || '/' || rating_games AS rating,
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
