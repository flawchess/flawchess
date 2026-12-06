"""Mutation run over the second cut of Phase 275 in bin/health_canaries.sql: the lichess-eval
lines of the position-row block and canaries n, o, p and q.

Each mutation is one change to the SQL, applied alone. tests/test_health_canaries_game_rows.py
is run and must fail ("killed"). The file is restored after every run and at the end.

    python3 .planning/phases/275-consistency-canaries/spike/mutate_canary_sql_cut2.py . [name part ...]

Run it from the repo root with nothing else using bin/health_canaries.sql. About 7 s a mutation.
A mutation is (name, context, old, new): `context` occurs once in the file, `old` once in it.
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
SQL = REPO / "bin/health_canaries.sql"
ORIGINAL = SQL.read_text()

W = "${CANARY_WINDOW_HOURS}"
LW = "${CANARY_LICHESS_WINDOW_HOURS}"
NB = "${CANARY_NOT_BEFORE}"
CAP = "${CANARY_CAP_ATTEMPTS}"
HI = "${CANARY_IMPOSSIBLE_GAME_WARN_PCT}"

POS_KIND = f"CASE WHEN g.full_eval_attempts >= {CAP} THEN 1\n              WHEN g.lichess_evals_at IS NOT NULL THEN 2 ELSE 0 END AS kind\n  FROM games"
POS_WHERE = (
    "  WHERE NOT u.is_guest\n    AND ((g.lichess_evals_at IS NULL\n"
    f"          AND g.full_evals_completed_at > greatest(now() - interval '{W} hours', timestamptz '{NB}'))\n"
    "      OR (g.lichess_evals_at IS NOT NULL\n"
    f"          AND g.full_evals_completed_at > now() - interval '{LW} hours'))\n"
    "), c AS (\n  SELECT g.kind,\n         count(*) AS all_rows,"
)
E_LINE = "CASE WHEN k.kind = 2 THEN ${CANARY_MIN_EVAL_ROWS} ELSE 0 END, NULL,\n      CASE WHEN k.kind = 2 THEN ${CANARY_LICHESS_MISSING_EVAL_WARN_PCT} ELSE ${CANARY_MISSING_EVAL_WARN_PCT} END"
LATER = (
    "           g.full_pv_completed_at IS NOT NULL OR g.best_moves_completed_at IS NOT NULL\n"
    "             OR g.blobs_completed_at IS NOT NULL OR g.maia_flaws_completed_at IS NOT NULL\n"
    "             OR g.facepalm_spread_completed_at IS NOT NULL OR g.facepalm_line_completed_at IS NOT NULL\n"
    "             OR g.facepalm_pre_completed_at IS NOT NULL OR g.facepalm_reply_completed_at IS NOT NULL AS later_stamp,"
)
ACC = (
    "           g.white_accuracy IS NOT NULL OR g.black_accuracy IS NOT NULL\n"
    "             OR g.white_acpl IS NOT NULL OR g.black_acpl IS NOT NULL AS accuracy,"
)
CNT = (
    "           g.white_mistakes IS NOT NULL OR g.white_blunders IS NOT NULL\n"
    "             OR g.black_mistakes IS NOT NULL OR g.black_blunders IS NOT NULL AS counts"
)
HAS = (
    "SELECT count(*) > 0 AND 100 * count(*) FILTER (WHERE gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL)\n"
    "                            >= ${CANARY_ANALYSED_MIN_EVAL_PCT} * count(*) AS has_evals\n"
    "    FROM game_positions gp\n"
    "    WHERE gp.user_id = g.user_id AND gp.game_id = g.id AND gp.ply < g.ply_count - 1"
)
W_FROM = "    FROM games g\n    WHERE g.full_evals_completed_at IS NULL\n  ) g"
MATES = "g.termination::text = 'checkmate' AND g.platform::text IN ('chess.com', 'lichess')) AS checkmates"
DRAWN = "g.termination::text = 'checkmate' AND g.platform::text IN ('chess.com', 'lichess')\n                          AND g.result::text = '1/2-1/2') AS drawn_checkmates"
O_DEN = (
    f"count(*) FILTER (WHERE CASE WHEN g.platform::text = 'lichess' AND g.imported_at > now() - interval '{W} hours'\n"
    "                                     THEN position('[%eval ' in g.pgn) > 0 END) AS pgn_eval_games"
)
O_NUM = (
    f"count(*) FILTER (WHERE CASE WHEN g.platform::text = 'lichess' AND g.imported_at > now() - interval '{W} hours'\n"
    "                                          AND g.lichess_evals_at IS NULL\n"
    "                                     THEN position('[%eval ' in g.pgn) > 0 END) AS pgn_eval_unstamped"
)
P_BAD = (
    "count(*) FILTER (WHERE (m.best_cp IS NULL AND m.best_mate IS NULL)\n"
    "                               OR (m.best_cp IS NOT NULL AND m.best_mate IS NOT NULL)\n"
    "                               OR m.ply >= g.ply_count OR m.maia_prob < 0 OR m.maia_prob > 1) AS impossible"
)
N_VERDICT = "CASE WHEN coalesce(v.of, 0) = 0 THEN 'no games'\n            WHEN v.hi IS NULL THEN 'info'\n            WHEN x.value > v.hi THEN 'WARN'"
Q_POP = (
    f"  WHERE g.full_evals_completed_at > greatest(now() - interval '{W} hours', timestamptz '{NB}')\n"
    f"    AND g.lichess_evals_at IS NULL AND NOT u.is_guest AND g.full_eval_attempts < {CAP}\n), e AS ("
)
Q_ENTRY = "WHERE r.endgame_class IS NOT NULL AND r.prev_ply IS NOT NULL AND r.prev_class IS DISTINCT FROM r.endgame_class"
Q_TAIL = "AND r.ply <= g.ply_count - 3"

M = [
    # ---- lichess-eval lines of the position-row block
    ("pos: lichess-eval labelled engine", POS_KIND, "THEN 2 ELSE 0", "THEN 0 ELSE 0"),
    ("pos: cap after lichess-eval", POS_KIND, f"CASE WHEN g.full_eval_attempts >= {CAP} THEN 1\n              WHEN g.lichess_evals_at IS NOT NULL THEN 2 ELSE 0 END", f"CASE WHEN g.lichess_evals_at IS NOT NULL THEN 2\n              WHEN g.full_eval_attempts >= {CAP} THEN 1 ELSE 0 END"),
    ("pos: guests read", POS_WHERE, "WHERE NOT u.is_guest", "WHERE true"),
    ("pos: lichess window is the engine window", POS_WHERE, f"now() - interval '{LW} hours'", f"now() - interval '{W} hours'"),
    ("pos: lichess games need the start date", POS_WHERE, f"> now() - interval '{LW} hours'", f"> greatest(now() - interval '{LW} hours', timestamptz '{NB}')"),
    *[(f"pos: lichess window on {col}", POS_WHERE, "AND g.full_evals_completed_at > now() - interval", f"AND g.{col} > now() - interval")
      for col in ("lichess_evals_at", "full_pv_completed_at", "imported_at")],
    ("pos: no lichess-eval game", POS_WHERE, "OR (g.lichess_evals_at IS NOT NULL\n", "OR (false\n"),
    ("pos: population not listed", "(VALUES (0, 'engine'), (1, 'attempt cap'), (2, 'lichess-eval')) AS k(kind, games)\nLEFT JOIN c ON c.kind = k.kind\nCROSS JOIN LATERAL (VALUES\n  (0, 'a rows", ", (2, 'lichess-eval')", ""),
    ("a: final row in the denominator", "count(*) FILTER (WHERE gp.ply < g.ply_count) AS move_rows", "<", "<="),
    ("a: final row counted", "gp.ply < g.ply_count AND gp.best_move IS NULL) AS best_move_missing", "gp.ply <", "gp.ply <="),
    ("a: last move not counted", "gp.ply < g.ply_count AND gp.best_move IS NULL) AS best_move_missing", "g.ply_count AND", "g.ply_count - 1 AND"),
    ("a: never counted", "gp.ply < g.ply_count AND gp.best_move IS NULL) AS best_move_missing", "gp.best_move IS NULL", "false"),
    ("a: not judged", "CASE WHEN k.kind = 2 THEN ${CANARY_NULL_BEST_MOVE_WARN_PCT}::numeric END", "k.kind = 2", "false"),
    ("a: has the row floor", "c.best_move_missing, c.move_rows, NULL::numeric, false, 0, NULL::numeric,", "false, 0, NULL", "false, ${CANARY_MIN_EVAL_ROWS}, NULL"),
    ("a: on the missing-eval threshold", "CASE WHEN k.kind = 2 THEN ${CANARY_NULL_BEST_MOVE_WARN_PCT}::numeric END", "${CANARY_NULL_BEST_MOVE_WARN_PCT}", "${CANARY_LICHESS_MISSING_EVAL_WARN_PCT}"),
    ("a: printed for engine games", "AND (k.kind = 2 OR v.ord > 0)", "k.kind = 2 OR v.ord > 0", "true"),
    ("a: never printed", "AND (k.kind = 2 OR v.ord > 0)", "k.kind = 2 OR v.ord > 0", "v.ord > 0"),
    ("e: lichess line on the engine threshold", E_LINE, "THEN ${CANARY_LICHESS_MISSING_EVAL_WARN_PCT} ELSE", "THEN ${CANARY_MISSING_EVAL_WARN_PCT} ELSE"),
    ("e: engine line on the lichess threshold", E_LINE, "ELSE ${CANARY_MISSING_EVAL_WARN_PCT} END", "ELSE ${CANARY_LICHESS_MISSING_EVAL_WARN_PCT} END"),
    ("e: lichess line without a floor", E_LINE, "THEN ${CANARY_MIN_EVAL_ROWS} ELSE 0 END", "THEN 0 ELSE 0 END"),
    ("e: engine line with a floor", E_LINE, "THEN ${CANARY_MIN_EVAL_ROWS} ELSE 0 END", "THEN ${CANARY_MIN_EVAL_ROWS} ELSE ${CANARY_MIN_EVAL_ROWS} END"),
    # ---- n
    *[(f"n later stamp: {col} dropped", LATER, f"g.{col} IS NOT NULL", "false") for col in (
        "full_pv_completed_at", "best_moves_completed_at", "blobs_completed_at", "maia_flaws_completed_at",
        "facepalm_spread_completed_at", "facepalm_line_completed_at", "facepalm_pre_completed_at", "facepalm_reply_completed_at")],
    ("n results: on stamped games", W_FROM, "WHERE g.full_evals_completed_at IS NULL", "WHERE true"),
    ("n results: evals ignored for stamps", "(WHERE NOT r.has_evals AND g.later_stamp) AS later_stamp", "NOT r.has_evals AND ", ""),
    ("n results: evals ignored for accuracy", "(WHERE NOT r.has_evals AND g.accuracy) AS leaked_accuracy", "NOT r.has_evals AND ", ""),
    ("n results: evals ignored for counts", "(WHERE NOT r.has_evals AND g.counts) AS leaked_counts", "NOT r.has_evals AND ", ""),
    ("n results: stamps read as accuracy", "(WHERE NOT r.has_evals AND g.accuracy) AS leaked_accuracy", "g.accuracy", "g.later_stamp"),
    ("n results: counts read as stamps", "(WHERE NOT r.has_evals AND g.later_stamp) AS later_stamp", "g.later_stamp", "g.counts"),
    ("n results: accuracy read as counts", "(WHERE NOT r.has_evals AND g.counts) AS leaked_counts", "g.counts", "g.accuracy"),
    ("n waiting: games without evals", "count(*) FILTER (WHERE r.has_evals) AS waiting_with_results", "r.has_evals", "NOT r.has_evals"),
    ("n waiting: every flagged game", "count(*) FILTER (WHERE r.has_evals) AS waiting_with_results", "r.has_evals", "true"),
    ("n waiting: judged", "w.waiting_with_results, c.unstamped, NULL)", "NULL", "0"),
    ("n evals: boundary exclusive", HAS, ">= ${CANARY_ANALYSED_MIN_EVAL_PCT}", "> ${CANARY_ANALYSED_MIN_EVAL_PCT}"),
    ("n evals: any eval is enough", HAS, ">= ${CANARY_ANALYSED_MIN_EVAL_PCT} * count(*)", "> 0"),
    ("n evals: constant ignored", HAS, "${CANARY_ANALYSED_MIN_EVAL_PCT}", "25"),
    ("n evals: one more row left out", HAS, "gp.ply < g.ply_count - 1", "gp.ply < g.ply_count - 2"),
    ("n evals: a single row is no analysis", HAS, "count(*) > 0 AND ", "count(*) > 1 AND "),
    ("n evals: game without rows has evals", HAS, "count(*) > 0 AND ", ""),
    ("n evals: mates are not evals", HAS, "gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL", "gp.eval_cp IS NOT NULL"),
    ("n evals: cp are not evals", HAS, "gp.eval_cp IS NOT NULL OR gp.eval_mate IS NOT NULL", "gp.eval_mate IS NOT NULL"),
    ("n evals: final-position eval counted", HAS, "gp.ply < g.ply_count - 1", "gp.ply < g.ply_count"),
    ("n evals: every row counted", HAS, "gp.ply < g.ply_count - 1", "true"),
    ("n evals: rows of any game", HAS, "gp.game_id = g.id AND ", ""),
    ("n entry stamp: never", "g.full_evals_completed_at IS NOT NULL AND g.evals_completed_at IS NULL) AS no_entry_stamp", "g.evals_completed_at IS NULL", "false"),
    ("n entry stamp: on games without the full stamp", "g.full_evals_completed_at IS NOT NULL AND g.evals_completed_at IS NULL) AS no_entry_stamp", "g.full_evals_completed_at IS NOT NULL AND ", ""),
    *[(f"n accuracy: {col} dropped", ACC, f"g.{col} IS NOT NULL", "false") for col in ("white_accuracy", "black_accuracy", "white_acpl", "black_acpl")],
    *[(f"n counts: {col} dropped", CNT, f"g.{col} IS NOT NULL", "false") for col in ("white_mistakes", "white_blunders", "black_mistakes", "black_blunders")],
    ("n unstamped: counts all", "count(*) FILTER (WHERE g.full_evals_completed_at IS NULL) AS unstamped", "g.full_evals_completed_at IS NULL", "true"),
    ("n bucket: bullet boundary inclusive", "g.time_control_seconds < ${CANARY_TC_BULLET_BELOW_S} THEN", "<", "<="),
    ("n bucket: blitz boundary inclusive", "g.time_control_seconds < ${CANARY_TC_BLITZ_BELOW_S} THEN", "<", "<="),
    ("n bucket: rapid boundary exclusive", "g.time_control_seconds <= ${CANARY_TC_RAPID_UP_TO_S} THEN", "<=", "<"),
    ("n bucket: bullet is blitz", "${CANARY_TC_BULLET_BELOW_S} THEN 'bullet'", "'bullet'", "'blitz'"),
    ("n bucket: rapid is classical", "${CANARY_TC_RAPID_UP_TO_S} THEN 'rapid'", "'rapid'", "'classical'"),
    ("n bucket: classical is rapid", "ELSE 'classical' END) AS bucket_off", "'classical'", "'rapid'"),
    ("n bucket: missing bucket passes", "g.time_control_bucket::text IS DISTINCT FROM", "IS DISTINCT FROM", "<>"),
    ("n bucket: games without a duration judged", "WHERE g.time_control_seconds IS NOT NULL AND g.time_control_bucket::text", "g.time_control_seconds IS NOT NULL", "true"),
    ("n bucket: denominator counts all", "count(g.time_control_seconds) AS timed", "g.time_control_seconds", "*"),
    ("n platform: lichess games counted", "g.platform::text <> 'lichess') AS lichess_eval_elsewhere", "<>", "="),
    ("n platform: never", "g.platform::text <> 'lichess') AS lichess_eval_elsewhere", "g.platform::text <> 'lichess'", "false"),
    ("n platform: denominator counts all", "count(g.lichess_evals_at) AS lichess_eval,", "g.lichess_evals_at", "*"),
    ("n drawn mate: decisive counted", DRAWN, "g.result::text = '1/2-1/2'", "g.result::text <> '1/2-1/2'"),
    ("n drawn mate: any draw", DRAWN, "g.termination::text = 'checkmate' AND ", ""),
    ("n drawn mate: pasted games", DRAWN, "g.platform::text IN ('chess.com', 'lichess')", "true"),
    ("n drawn mate: lichess left out", DRAWN, "IN ('chess.com', 'lichess')", "IN ('chess.com')"),
    ("n drawn mate: denominator counts all", MATES, "g.termination::text = 'checkmate' AND ", ""),
    ("n drawn mate: denominator with pasted games", MATES, "g.platform::text IN ('chess.com', 'lichess')", "true"),
    ("n stamps not judged", f"w.later_stamp, c.unstamped, {HI}::numeric)", f"{HI}::numeric", "NULL::numeric"),
    ("n stamps denominator", f"w.later_stamp, c.unstamped, {HI}::numeric)", "c.unstamped", "c.games"),
    ("n accuracy not judged", f"w.leaked_accuracy, c.unstamped, {HI})", HI, "NULL"),
    ("n accuracy denominator", f"w.leaked_accuracy, c.unstamped, {HI})", "c.unstamped", "c.games"),
    ("n counts not judged", f"w.leaked_counts, c.unstamped, {HI})", HI, "NULL"),
    ("n counts denominator", f"w.leaked_counts, c.unstamped, {HI})", "c.unstamped", "c.games"),
    ("n entry stamp not judged", f"c.no_entry_stamp, c.games - c.unstamped, {HI})", HI, "NULL"),
    ("n entry stamp denominator", f"c.no_entry_stamp, c.games - c.unstamped, {HI})", "c.games - c.unstamped", "c.games"),
    ("n bucket not judged", f"c.bucket_off, c.timed, {HI})", HI, "NULL"),
    ("n platform not judged", f"c.lichess_eval_elsewhere, c.lichess_eval, {HI})", HI, "NULL"),
    ("n drawn mate not judged", f"c.drawn_checkmates, c.checkmates, {HI})", HI, "NULL"),
    # each judged n line on the constant of canary o, and o on n's (the reviewer's survivors)
    *[(f"n constant swapped: {col}", f"{col}, {HI}" + ("::numeric)" if col == "w.later_stamp, c.unstamped" else ")"), HI, "${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT}") for col in (
        "w.later_stamp, c.unstamped", "w.leaked_accuracy, c.unstamped", "w.leaked_counts, c.unstamped",
        "c.no_entry_stamp, c.games - c.unstamped", "c.bucket_off, c.timed",
        "c.lichess_eval_elsewhere, c.lichess_eval", "c.drawn_checkmates, c.checkmates")],
    ("o constant swapped", "c.pgn_eval_unstamped, c.pgn_eval_games, ${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT})", "${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT}", HI),
    ("n verdict: at the threshold", N_VERDICT, "x.value > v.hi", "x.value >= v.hi"),
    ("n verdict: no games reads ok", N_VERDICT, "coalesce(v.of, 0) = 0", "false"),
    ("n verdict: info is judged", N_VERDICT, "WHEN v.hi IS NULL THEN 'info'", "WHEN false THEN 'info'"),
    # ---- o
    ("o numerator: stamp ignored", O_NUM, "AND g.lichess_evals_at IS NULL", "AND true"),
    ("o numerator: stamped games", O_NUM, "AND g.lichess_evals_at IS NULL", "AND g.lichess_evals_at IS NOT NULL"),
    ("o numerator: any platform", O_NUM, "g.platform::text = 'lichess'", "true"),
    ("o numerator: no window", O_NUM, f"g.imported_at > now() - interval '{W} hours'", "true"),
    ("o numerator: any comment", O_NUM, "'[%eval '", "'[%'"),
    ("o denominator: any platform", O_DEN, "g.platform::text = 'lichess'", "true"),
    ("o denominator: no window", O_DEN, f"g.imported_at > now() - interval '{W} hours'", "true"),
    ("o denominator: any comment", O_DEN, "'[%eval '", "'[%'"),
    ("o not judged", "c.pgn_eval_unstamped, c.pgn_eval_games, ${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT})", "${CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT}", "NULL"),
    # ---- p
    ("p: no window", f"WHERE g.best_moves_completed_at > now() - interval '{W} hours'", f"> now() - interval '{W} hours'", "IS NOT NULL"),
    ("p: games with rows counted", "count(*) FILTER (WHERE r.n_rows = 0) AS without_rows", "= 0", "> 0"),
    ("p: rows of any game", "FROM game_best_moves m WHERE m.game_id = g.id", "m.game_id = g.id", "true"),
    ("p bad: no eval dropped", P_BAD, "(m.best_cp IS NULL AND m.best_mate IS NULL)", "(false)"),
    ("p bad: cp and mate dropped", P_BAD, "(m.best_cp IS NOT NULL AND m.best_mate IS NOT NULL)", "(false)"),
    ("p bad: ply dropped", P_BAD, "m.ply >= g.ply_count", "false"),
    ("p bad: ply of the final row passes", P_BAD, "m.ply >= g.ply_count", "m.ply > g.ply_count"),
    ("p bad: last move fails", P_BAD, "m.ply >= g.ply_count", "m.ply >= g.ply_count - 1"),
    ("p bad: negative probability dropped", P_BAD, "m.maia_prob < 0", "false"),
    ("p bad: probability zero fails", P_BAD, "m.maia_prob < 0", "m.maia_prob <= 0"),
    ("p bad: probability above one dropped", P_BAD, "m.maia_prob > 1)", "false)"),
    ("p bad: probability one fails", P_BAD, "m.maia_prob > 1)", "m.maia_prob >= 1)"),
    ("p without rows: judged", "b.without_rows, b.stamped, NULL)", "NULL", "0"),
    ("p impossible: judged", "b.impossible, b.bm_rows, NULL)", "NULL", "0"),
    # ---- q
    ("q: lichess-eval games read", Q_POP, "AND g.lichess_evals_at IS NULL ", "AND true "),
    ("q: guests read", Q_POP, "AND NOT u.is_guest ", "AND true "),
    ("q: attempt-cap games read", Q_POP, f"AND g.full_eval_attempts < {CAP}", "AND true"),
    ("q: no start date", Q_POP, f"> greatest(now() - interval '{W} hours', timestamptz '{NB}')", f"> now() - interval '{W} hours'"),
    ("q: no window", Q_POP, f"> greatest(now() - interval '{W} hours', timestamptz '{NB}')", f"> timestamptz '{NB}'"),
    ("q entry: the game's first row", Q_ENTRY, "r.prev_ply IS NOT NULL AND ", ""),
    ("q entry: leaving an endgame", Q_ENTRY, "r.endgame_class IS NOT NULL AND ", ""),
    ("q entry: only out of no class", Q_ENTRY, "r.prev_class IS DISTINCT FROM r.endgame_class", "r.prev_class IS NULL"),
    ("q entry: every endgame row", Q_ENTRY, "r.prev_class IS DISTINCT FROM r.endgame_class", "true"),
    ("q entry: one move after is enough", Q_TAIL, "- 3", "- 2"),
    ("q entry: three moves after needed", Q_TAIL, "- 3", "- 4"),
    ("q entry: any row", Q_TAIL, "r.ply <= g.ply_count - 3", "true"),
    ("q at: one ply early", "f.ply = e.ply)) AS flaw_at", "e.ply)", "e.ply - 1)"),
    ("q at: one ply late", "f.ply = e.ply)) AS flaw_at", "e.ply)", "e.ply + 1)"),
    ("q after: two plies", "f.ply = e.ply + 1)) AS flaw_after", "+ 1", "+ 2"),
    ("q after: the entry", "f.ply = e.ply + 1)) AS flaw_after", "+ 1", "+ 0"),
    ("q two after: one ply", "f.ply = e.ply + 2)) AS flaw_two_after", "+ 2", "+ 1"),
    ("q two after: three plies", "f.ply = e.ply + 2)) AS flaw_two_after", "+ 2", "+ 3"),
    ("q: flaws of another game", "f.game_id = e.id AND f.ply = e.ply)) AS flaw_at", "f.game_id = e.id AND ", ""),
    ("q verdict: no games reads info", "CASE WHEN c.entries = 0 THEN 'no games' ELSE 'info' END", "c.entries = 0", "false"),
]

only = sys.argv[2:] or None
survived, broken, ran = [], [], 0
try:
    for name, context, old, new in M:
        if only and not any(o in name for o in only):
            continue
        if ORIGINAL.count(context) != 1 or context.count(old) != 1:
            broken.append(name)
            print(f"BROKEN   {name}: context occurs {ORIGINAL.count(context)} times, old text {context.count(old)} times in it", flush=True)
            continue
        ran += 1
        SQL.write_text(ORIGINAL.replace(context, context.replace(old, new)))
        r = subprocess.run(
            [str(REPO / ".venv/bin/python"), "-m", "pytest", "tests/test_health_canaries_game_rows.py", "-q", "-x", "-p", "no:warnings", "-p", "no:xdist"],
            cwd=REPO, capture_output=True, text=True,
        )
        tail = [line for line in r.stdout.splitlines() if "passed" in line or "failed" in line or "error" in line][-1:]
        failed = [line.split("::")[-1][:90] for line in r.stdout.splitlines() if line.startswith("FAILED")][:1]
        if r.returncode == 0:
            survived.append(name)
            print(f"SURVIVED {name}", flush=True)
        else:
            print(f"killed   {name}  <- {failed or tail}", flush=True)
finally:
    SQL.write_text(ORIGINAL)
print(f"\n{ran} run: {ran - len(survived)} killed, {len(survived)} survived, {len(broken)} broken")
for s in survived:
    print("  survived:", s)
