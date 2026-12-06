"""Mutation run over the k/l/m block of bin/health_canaries.sql (Phase 275, AC-8).

Each mutation is one change to the SQL, applied alone. The consistency test module is run
and must fail ("killed"). The file is restored after every run and at the end.

    python3 .planning/phases/275-consistency-canaries/spike/mutate_canary_sql.py . [name part ...]

Run it from the repo root with nothing else using bin/health_canaries.sql. About 12 s a
mutation. One mutation is expected to survive: "pgn: read for engine games" changes no
output (it only parses PGNs nobody reads).
"""
import subprocess
import sys
from pathlib import Path

REPO = Path(sys.argv[1]).resolve()
SQL = REPO / "bin/health_canaries.sql"
ORIGINAL = SQL.read_text()

# (name, old, new, occurrence index or None when unique)
M = [
    ("mover sign", "CASE WHEN r.ply % 2 = 0 THEN 1 ELSE -1 END AS s", "CASE WHEN r.ply % 2 = 0 THEN -1 ELSE 1 END AS s", None),
    ("prev cp over a gap", "CASE WHEN r.prev_ply = r.ply - 1 THEN r.prev_cp END", "CASE WHEN r.prev_ply < r.ply THEN r.prev_cp END", None),
    ("prev mate over a gap", "CASE WHEN r.prev_ply = r.ply - 1 THEN r.prev_mt END", "CASE WHEN r.prev_ply < r.ply THEN r.prev_mt END", None),
    ("next pv over a gap", "CASE WHEN r.next_ply = r.ply + 1 THEN r.next_pv END", "CASE WHEN r.next_ply > r.ply THEN r.next_pv END", None),
    ("blunder reads as mistake", "${CANARY_FLAW_BLUNDER_DROP} THEN 2", "${CANARY_FLAW_BLUNDER_DROP} THEN 1", None),
    ("blunder drop is the mistake drop", "x.es_drop >= ${CANARY_FLAW_BLUNDER_DROP}", "x.es_drop >= ${CANARY_FLAW_MISTAKE_DROP}", None),
    ("mistake not implied", "${CANARY_FLAW_MISTAKE_DROP} THEN 1 ELSE 0 END", "${CANARY_FLAW_MISTAKE_DROP} THEN 0 ELSE 0 END", None),
    ("es drop sign", "- 1 / (1 + exp(-${CANARY_FLAW_ES_K}::float8 * p.s * p.cp))", "- 1 / (1 + exp(${CANARY_FLAW_ES_K}::float8 * p.s * p.cp))", None),
    ("missing eval implies", "OR (p.pcp IS NULL AND p.pmt IS NULL) THEN NULL", "OR (false) THEN NULL", None),
    ("mate created: decided is a mistake", "< -${CANARY_FLAW_MATE_DECIDED_CP} THEN 0", "< -${CANARY_FLAW_MATE_DECIDED_CP} THEN 1", None),
    ("mate created: lopsided is a blunder", "< -${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 1 ELSE 2 END", "< -${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 2 ELSE 2 END", None),
    ("mate created: ladder thresholds swapped", "p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_LOPSIDED_CP}", "p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_DECIDED_CP}", None),
    ("mate created: for the mover", "WHEN p.pmt IS NULL AND p.s * p.mt < 0 THEN", "WHEN p.pmt IS NULL AND p.s * p.mt > 0 THEN", None),
    ("mate lost: decided is a mistake", "> ${CANARY_FLAW_MATE_DECIDED_CP} THEN 0", "> ${CANARY_FLAW_MATE_DECIDED_CP} THEN 1", None),
    ("mate lost: lopsided is a blunder", "> ${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 1 ELSE 2 END", "> ${CANARY_FLAW_MATE_LOPSIDED_CP} THEN 2 ELSE 2 END", None),
    ("mate lost: ladder thresholds swapped", "p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_LOPSIDED_CP}", "p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_DECIDED_CP}", None),
    ("mate lost: not into a mate against", "AND (p.mt IS NULL OR p.s * p.mt < 0) THEN", "AND (p.mt IS NULL) THEN", None),
    ("mate lost: any next mate", "AND (p.mt IS NULL OR p.s * p.mt < 0) THEN", "AND (true) THEN", None),
    ("mate lost: the opponent's mate", "WHEN p.s * p.pmt > 0 AND (p.mt", "WHEN p.s * p.pmt < 0 AND (p.mt", None),
    ("other mate transitions imply", "ELSE 0 END AS expect", "ELSE 1 END AS expect", None),
    ("severity not compared", "AND j.severity <> j.expect) AS other_severity", "AND false) AS other_severity", None),
    ("not_stored counts nothing", "(WHERE j.implied AND NOT j.stored) AS not_stored", "(WHERE j.implied AND NOT j.stored AND false) AS not_stored", None),
    ("not_implied counts nothing", "(WHERE j.stored AND NOT j.implied) AS not_implied", "(WHERE j.stored AND NOT j.implied AND false) AS not_implied", None),
    ("full join becomes left join", "      FULL JOIN (", "      LEFT JOIN (", None),
    ("allowed: mate for the mover", "d.s * d.mt < 0\n               AND (fl.allowed_depth", "d.s * d.mt > 0\n               AND (fl.allowed_depth", None),
    ("allowed: no mate needed", "d.s * d.mt < 0\n               AND (fl.allowed_depth", "true\n               AND (fl.allowed_depth", None),
    ("allowed: depth off by one", "fl.allowed_depth = 2 * abs(d.mt) - 2", "fl.allowed_depth = 2 * abs(d.mt) - 1", None),
    ("allowed: line depth off by one", "string_to_array(d.next_pv, ' '), 1) - 1", "string_to_array(d.next_pv, ' '), 1) - 2", None),
    ("allowed: cap inclusive", "string_to_array(d.next_pv, ' '), 1) < ${CANARY_LINE_CAP_PLIES}", "string_to_array(d.next_pv, ' '), 1) <= ${CANARY_LINE_CAP_PLIES}", None),
    ("allowed: line of the flaw's row", "string_to_array(d.next_pv, ' '), 1) - 1", "string_to_array(d.pv, ' '), 1) - 1", None),
    ("allowed: off never counted", "AND NOT j.allowed_mate_fits) AS allowed_mate_off", "AND false) AS allowed_mate_off", None),
    ("missed: mate against the mover", "d.s * d.pmt > 0\n               AND (fl.missed_depth", "d.s * d.pmt < 0\n               AND (fl.missed_depth", None),
    ("missed: no mate needed", "d.s * d.pmt > 0\n               AND (fl.missed_depth", "true\n               AND (fl.missed_depth", None),
    ("missed: mate of the flaw's row", "fl.missed_depth = 2 * abs(d.pmt) - 2", "fl.missed_depth = 2 * abs(d.mt) - 2", None),
    ("missed: depth off by one", "fl.missed_depth = 2 * abs(d.pmt) - 2", "fl.missed_depth = 2 * abs(d.pmt) - 1", None),
    ("missed: line depth off by one", "string_to_array(d.pv, ' '), 1) - 1", "string_to_array(d.pv, ' '), 1) - 2", None),
    ("missed: cap inclusive", "string_to_array(d.pv, ' '), 1) < ${CANARY_LINE_CAP_PLIES}", "string_to_array(d.pv, ' '), 1) <= ${CANARY_LINE_CAP_PLIES}", None),
    ("missed: line of the next row", "string_to_array(d.pv, ' '), 1) - 1", "string_to_array(d.next_pv, ' '), 1) - 1", None),
    ("missed: off never counted", "AND NOT j.missed_mate_fits) AS missed_mate_off", "AND false) AS missed_mate_off", None),
    ("allowed: a mate motif dropped", "f.allowed_tactic_motif IN (7, 8, 18, 19, 20, 21, 22, 23, 24)", "f.allowed_tactic_motif IN (7, 18, 19, 20, 21, 22, 23, 24)", None),
    ("allowed: fork counts as mate", "f.allowed_tactic_motif IN (7, 8,", "f.allowed_tactic_motif IN (1, 7, 8,", None),
    ("missed: fork counts as mate", "f.missed_tactic_motif IN (7, 8,", "f.missed_tactic_motif IN (1, 7, 8,", None),
    ("mated: for the mover", "coalesce(d.s * d.mt < 0, false) AS mated", "coalesce(d.s * d.mt > 0, false) AS mated", None),
    ("tagged share ignores the tag", "j.stored AND j.mated AND j.allowed_mate_tag) AS mate_flaws_tagged", "j.stored AND j.mated) AS mate_flaws_tagged", None),
    ("pgn: read for engine games", "CASE WHEN g.lichess_evals_at IS NOT NULL THEN g.pgn END AS pgn", "g.pgn AS pgn", None),
    ("guests are read", "WHERE NOT u.is_guest\n    AND ((g.lichess_evals_at IS NULL\n          AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}'))\n      OR (g.lichess_evals_at IS NOT NULL\n          AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours')\n      OR (g.full_evals_completed_at IS NOT NULL\n          AND g.id % ${CANARY_SAMPLE_MODULUS}", "WHERE true\n    AND ((g.lichess_evals_at IS NULL\n          AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}'))\n      OR (g.lichess_evals_at IS NOT NULL\n          AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours')\n      OR (g.full_evals_completed_at IS NOT NULL\n          AND g.id % ${CANARY_SAMPLE_MODULUS}", None),
    ("attempt cap one higher", "CASE WHEN g.full_eval_attempts >= ${CANARY_CAP_ATTEMPTS} THEN 1\n              WHEN g.lichess_evals_at IS NULL\n                   AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}') THEN 0\n              WHEN g.lichess_evals_at IS NOT NULL\n                   AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours' THEN 2\n              WHEN g.lichess_evals_at IS NULL THEN 3", "CASE WHEN g.full_eval_attempts > ${CANARY_CAP_ATTEMPTS} THEN 1\n              WHEN g.lichess_evals_at IS NULL\n                   AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}') THEN 0\n              WHEN g.lichess_evals_at IS NOT NULL\n                   AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours' THEN 2\n              WHEN g.lichess_evals_at IS NULL THEN 3", None),
    ("older engine labelled lichess", "              WHEN g.lichess_evals_at IS NULL THEN 3\n", "              WHEN g.lichess_evals_at IS NULL THEN 4\n", None),
    ("older lichess labelled engine", "              ELSE 4 END AS kind,", "              ELSE 3 END AS kind,", None),
    ("sample: every older game", "AND g.id % ${CANARY_SAMPLE_MODULUS} = (current_date - date '2026-01-01') % ${CANARY_SAMPLE_MODULUS}))", "AND true))", None),
    ("sample: yesterday's slice", "(current_date - date '2026-01-01') % ${CANARY_SAMPLE_MODULUS}))", "(current_date - 1 - date '2026-01-01') % ${CANARY_SAMPLE_MODULUS}))", None),
    ("sample: no older game", "      OR (g.full_evals_completed_at IS NOT NULL\n          AND g.id %", "      OR (false\n          AND g.id %", None),
    ("attempt cap is judged", "WHEN k.kind = 1 OR (v.lo IS NULL AND v.hi IS NULL) THEN 'info'\n            WHEN coalesce(v.of, 0) < v.floor THEN 'low n'\n            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", "WHEN (v.lo IS NULL AND v.hi IS NULL) THEN 'info'\n            WHEN coalesce(v.of, 0) < v.floor THEN 'low n'\n            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", None),
    ("floor ignored", "WHEN coalesce(v.of, 0) < v.floor THEN 'low n'\n            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", "WHEN false THEN 'low n'\n            WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", None),
    ("minimum not judged", "WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", "WHEN x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", None),
    ("maximum not judged", "WHEN x.value < v.lo OR x.value > v.hi THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", "WHEN x.value < v.lo THEN 'WARN'\n            ELSE 'ok' END AS verdict\nFROM (VALUES (0, 'engine', false, false), (1, 'attempt cap', false, false), (2, 'lichess-eval', false, true),\n             (3, 'older engine', true, false)", None),
    ("k missing: judged on older games", "ck.not_stored, ck.implied, 0, NULL::numeric,\n      CASE WHEN NOT k.older THEN", "ck.not_stored, ck.implied, 0, NULL::numeric,\n      CASE WHEN true THEN", None),
    ("k missing: not judged", "ck.not_stored, ck.implied, 0, NULL::numeric,\n      CASE WHEN NOT k.older THEN", "ck.not_stored, ck.implied, 0, NULL::numeric,\n      CASE WHEN false THEN", None),
    ("k extra: not judged", "ck.not_implied, ck.stored, 0, NULL,\n      CASE WHEN NOT k.older THEN", "ck.not_implied, ck.stored, 0, NULL,\n      CASE WHEN false THEN", None),
    ("k severity: not judged", "ck.other_severity, ck.matched, 0, NULL,\n      CASE WHEN NOT k.older THEN", "ck.other_severity, ck.matched, 0, NULL,\n      CASE WHEN false THEN", None),
    ("k games: judged on the day", "CASE WHEN k.older THEN ${CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT} END", "CASE WHEN true THEN ${CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT} END", None),
    ("k games: never judged", "CASE WHEN k.older THEN ${CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT} END", "CASE WHEN false THEN ${CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT} END", None),
    ("k games: no floor", "ck.games_off, ck.games, ${CANARY_MIN_GAMES}, NULL,", "ck.games_off, ck.games, 0, NULL,", None),
    ("k games: missing flaws do not count", "WHERE not_stored > 0 OR not_implied > 0 OR other_severity > 0", "WHERE not_implied > 0 OR other_severity > 0", None),
    ("l tagged: not judged", "${CANARY_MIN_RESULT_GAMES}, ${CANARY_MATE_TAGGED_MIN_PCT}, NULL),", "${CANARY_MIN_RESULT_GAMES}, NULL, NULL),", None),
    ("l tagged: no floor", "ck.mate_flaws_tagged, ck.mate_flaws, ${CANARY_MIN_RESULT_GAMES},", "ck.mate_flaws_tagged, ck.mate_flaws, 0,", None),
    ("m: not judged", "cm.pgn_differ, cm.pgn_evals, 0, NULL, ${CANARY_PGN_EVAL_MISMATCH_WARN_PCT}),", "cm.pgn_differ, cm.pgn_evals, 0, NULL, NULL),", None),
    ("empty day prints nothing", "WHERE (k.kind = 0 OR ck.kind IS NOT NULL) AND", "WHERE (ck.kind IS NOT NULL) AND", None),
    ("every kind always printed", "WHERE (k.kind = 0 OR ck.kind IS NOT NULL) AND", "WHERE (true) AND", None),
    ("pgn: unparsed not judged", "cm.pgn_games_unparsed, cm.pgn_games, 0, NULL, ${CANARY_PGN_EVAL_MISMATCH_WARN_PCT})", "cm.pgn_games_unparsed, cm.pgn_games, 0, NULL, NULL)", None),
    ("pgn: unparsed never counted", "count(*) FILTER (WHERE unparsed) AS pgn_games_unparsed", "count(*) FILTER (WHERE false) AS pgn_games_unparsed", None),
    ("pgn lines on engine games", "AND (k.lichess OR NOT v.pgn_line)", "AND (true)", None),
    ("l allowed: not judged", "ck.allowed_mate_off, ck.allowed_mate_tags, 0, NULL,\n      CASE WHEN NOT k.lichess THEN", "ck.allowed_mate_off, ck.allowed_mate_tags, 0, NULL,\n      CASE WHEN false THEN", None),
    ("l allowed: judged on lichess-eval games", "ck.allowed_mate_off, ck.allowed_mate_tags, 0, NULL,\n      CASE WHEN NOT k.lichess THEN", "ck.allowed_mate_off, ck.allowed_mate_tags, 0, NULL,\n      CASE WHEN true THEN", None),
    ("l missed: not judged", "ck.missed_mate_off, ck.missed_mate_tags, 0, NULL,\n      CASE WHEN NOT k.lichess THEN", "ck.missed_mate_off, ck.missed_mate_tags, 0, NULL,\n      CASE WHEN false THEN", None),
    ("l missed: judged on lichess-eval games", "ck.missed_mate_off, ck.missed_mate_tags, 0, NULL,\n      CASE WHEN NOT k.lichess THEN", "ck.missed_mate_off, ck.missed_mate_tags, 0, NULL,\n      CASE WHEN true THEN", None),
    ("ladder: mate created, decided inclusive", "p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_DECIDED_CP}", "p.s * coalesce(p.pcp, 0) <= -${CANARY_FLAW_MATE_DECIDED_CP}", None),
    ("ladder: mate created, lopsided inclusive", "p.s * coalesce(p.pcp, 0) < -${CANARY_FLAW_MATE_LOPSIDED_CP}", "p.s * coalesce(p.pcp, 0) <= -${CANARY_FLAW_MATE_LOPSIDED_CP}", None),
    ("ladder: mate lost, decided inclusive", "p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_DECIDED_CP}", "p.s * coalesce(p.cp, 0) >= ${CANARY_FLAW_MATE_DECIDED_CP}", None),
    ("ladder: mate lost, lopsided inclusive", "p.s * coalesce(p.cp, 0) > ${CANARY_FLAW_MATE_LOPSIDED_CP}", "p.s * coalesce(p.cp, 0) >= ${CANARY_FLAW_MATE_LOPSIDED_CP}", None),
    ("windows swapped: engine", "WHEN g.lichess_evals_at IS NULL\n                   AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_WINDOW_HOURS} hours'", "WHEN g.lichess_evals_at IS NULL\n                   AND g.full_evals_completed_at > greatest(now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours'", None),
    ("windows swapped: lichess-eval", "WHEN g.lichess_evals_at IS NOT NULL\n                   AND g.full_evals_completed_at > now() - interval '${CANARY_LICHESS_WINDOW_HOURS} hours'", "WHEN g.lichess_evals_at IS NOT NULL\n                   AND g.full_evals_completed_at > now() - interval '${CANARY_WINDOW_HOURS} hours'", None),
    ("not-before ignored", "greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '${CANARY_NOT_BEFORE}') THEN 0", "greatest(now() - interval '${CANARY_WINDOW_HOURS} hours', timestamptz '1970-01-01') THEN 0", None),
    ("pgn: row n instead of n - 1", "gp.ply = e.moves - 1", "gp.ply = e.moves", None),
    ("pgn: cp without clamp", "greatest(-${CANARY_PGN_EVAL_CP_CLAMP}, least(${CANARY_PGN_EVAL_CP_CLAMP}, round(e.v::numeric * 100)))", "round(e.v::numeric * 100)", None),
    ("pgn: mate without clamp", "greatest(-${CANARY_PGN_EVAL_MATE_CLAMP}, least(${CANARY_PGN_EVAL_MATE_CLAMP}, round(substr(e.v, 2)::numeric)))", "round(substr(e.v, 2)::numeric)", None),
    ("pgn: scale", "round(e.v::numeric * 100)", "round(e.v::numeric * 10)", None),
    ("pgn: stored cp without clamp", "greatest(-${CANARY_PGN_EVAL_CP_CLAMP}, least(${CANARY_PGN_EVAL_CP_CLAMP}, gp.eval_cp))", "gp.eval_cp", None),
    ("pgn: stored mate without clamp", "greatest(-${CANARY_PGN_EVAL_MATE_CLAMP}, least(${CANARY_PGN_EVAL_MATE_CLAMP}, gp.eval_mate))", "gp.eval_mate", None),
    ("pgn: headers are read as movetext", """split_part(g.pgn, '"]' || chr(10), -1)""", "g.pgn", None),
    ("pgn: first header split instead of last", """split_part(g.pgn, '"]' || chr(10), -1)""", """split_part(g.pgn, '"]' || chr(10), 2)""", None),
    ("pgn: token before the marker", "lag(t.tok) OVER o = '[%eval' AS is_eval", "lead(t.tok) OVER o = '[%eval' AS is_eval", None),
    ("pgn: castling is not a move", "OVER o AS moves,", "OVER o AS moves_x,\n               count(*) FILTER (WHERE t.tok <> '' AND position(left(t.tok, 1) in 'abcdefghNBRQK') > 0) OVER o AS moves,", None),
    ("pgn: move count not checked", "a.moves IS DISTINCT FROM g.ply_count OR a.unread > 0 AS unparsed", "a.moves IS NULL OR a.unread > 0 AS unparsed", None),
    ("pgn: unread eval not checked", "a.moves IS DISTINCT FROM g.ply_count OR a.unread > 0 AS unparsed", "a.moves IS DISTINCT FROM g.ply_count AS unparsed", None),
    ("pgn: mate left beside a cp", "ELSE gp.eval_mate IS NULL AND gp.eval_cp IS NOT NULL", "ELSE gp.eval_cp IS NOT NULL", None),
    ("pgn: cp left beside a mate", "THEN gp.eval_cp IS NULL AND gp.eval_mate IS NOT NULL", "THEN gp.eval_mate IS NOT NULL", None),
    ("pgn: missing cp reads as the clamp", "ELSE gp.eval_mate IS NULL AND gp.eval_cp IS NOT NULL", "ELSE gp.eval_mate IS NULL", None),
    ("pgn: missing mate reads as the clamp", "THEN gp.eval_cp IS NULL AND gp.eval_mate IS NOT NULL", "THEN gp.eval_cp IS NULL", None),
    ("pgn: games off never counted", "count(*) FILTER (WHERE differ > 0) AS pgn_games_off", "count(*) FILTER (WHERE false) AS pgn_games_off", None),
]

only = sys.argv[2:] or None
survived, broken, ran = [], [], 0
try:
    for name, old, new, _ in M:
        if only and not any(o in name for o in only):
            continue
        n = ORIGINAL.count(old)
        if n != 1:
            broken.append((name, n))
            print(f"BROKEN   {name}: old text occurs {n} times", flush=True)
            continue
        ran += 1
        SQL.write_text(ORIGINAL.replace(old, new))
        r = subprocess.run(
            [str(REPO / ".venv/bin/python"), "-m", "pytest", "tests/test_health_canaries_consistency.py", "-q", "-x", "-p", "no:warnings", "-p", "no:xdist"],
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
