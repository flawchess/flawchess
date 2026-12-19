#!/usr/bin/env bash
# Read-only production health snapshot for the morning health check
# (bin/morning_health_check.sh). Prints labelled sections; never changes
# anything on the server. Each probe is independent: one failing probe
# prints its error and the rest still run (no `set -e` on purpose).
#
# Usage: bin/health_check.sh

set -uo pipefail

SITE="https://flawchess.com"
ANALYTICS="https://analytics.flawchess.com"
SSH_HOST="flawchess"
REPO="flawchess/flawchess"
SECURITY_HEADERS="strict-transport-security x-content-type-options referrer-policy permissions-policy content-security-policy"
CURL_TIMEOUT_S=15
LONG_QUERY_MIN=5
STUCK_IMPORT_HOURS=2
WORKER_QUIET_HOURS=1
# Eval-pipeline canaries (Phase 271, SEED-261202-k8r): engine games completed in the last
# CANARY_WINDOW_HOURS, guests and lichess-eval games excluded. WARN only, never FAIL.
# Thresholds reset 2026-12-09 from the first week after the fix (Phase 271 AC-9, daily
# readings 2026-12-05 to 2026-12-09). Before the fix: 2.09% (a), 2,476 of 14,908 lines (b),
# 3.9% against 8.8% / 6.8% (c, ratio 0.50). After: a 0.03 to 0.15% per day; b 0 on
# most days, 1 line on 2026-12-04 (duplicate submit, fixed in release #540) and 2 on
# 2026-12-06 (healed since, not traced); c ratio 0.96 to 1.16.
CANARY_WINDOW_HOURS=24
# Games completed before the fix went live are known-bad and are left out, so the first
# morning after the deploy does not warn about old damage. Overridable from the
# environment to look at older games (the backlog is repaired later in Phase 271).
CANARY_NOT_BEFORE="${CANARY_NOT_BEFORE:-2026-12-03 00:00:00+00}"
# Games stamped at the attempt cap (Path C) are listed on their own line: their
# leftovers are expected. full_eval_attempts stays at MAX_EVAL_ATTEMPTS - 1 on that path.
CANARY_CAP_ATTEMPTS=4
# (a) share of non-last rows without a best move, in percent. About 3x the worst day
# after the fix, 4x below the level before it.
CANARY_NULL_BEST_MOVE_WARN_PCT=0.5
# (b) number of `[]` flaw lines whose node-0 row has no pv, outside attempt-cap games.
CANARY_EMPTY_LINE_WARN_COUNT=0
# (c) flaw rate at the middlegame entry ply, as a percentage of the mean rate one ply
# before and after it; judged only from CANARY_MIN_ENTRY_GAMES games on. The defect sat
# at 50%, healthy days at 96 to 116%; 70% is about 3 standard deviations below 100% at
# 500 games, so a quiet day below that floor is not judged.
CANARY_ENTRY_FLAW_WARN_PCT_OF_NEIGHBOURS=70
CANARY_MIN_ENTRY_GAMES=500
# (s) engine games without the full-eval stamp whose middlegame-entry eval sits on the entry
# row, the layout before Phase 281 (SEED-261202-e4n). 0 after the row move: one case means a
# writer stores entry evals the old way again.
CANARY_OLD_ENTRY_LAYOUT_WARN_COUNT=0
# Canaries d to j (Phase 272, SEED-261204-w3p). The SQL of all canaries lives in
# bin/health_canaries.sql, which explains each check; every CANARY_* constant here is
# passed to it. Thresholds reset 2026-12-19 from the 14 daily readings of 2026-12-05 to
# 2026-12-18 (Phase 272 AC-12). "Range" in the comments is the lowest and highest judged
# day, engine and lichess-eval games together, without the days a real defect warned.
# Lichess-eval games get their own window, 72 h: in 24 h their flaw lines stayed under
# the floor on 7 of 13 days, and a quiet stretch was never judged. The price is that a
# defect keeps warning for three mornings after its fix.
CANARY_LICHESS_WINDOW_HOURS=72
# Floors: a share whose denominator is below its floor is printed without a verdict.
CANARY_MIN_FLAW_ROWS=1000
CANARY_MIN_GAMES=100
CANARY_MIN_EVAL_ROWS=20000
CANARY_MIN_RESULT_GAMES=100
CANARY_CACHE_MIN_ROWS=500
CANARY_IMPORT_MIN_GAMES=50
# (d) a stored line of this many plies or fewer is short; share among lines that can be
# longer, in percent. Range 0.06 to 0.77% (27% before the Phase 252 fix).
CANARY_SHORT_LINE_MAX_PLIES=2
CANARY_SHORT_LINE_WARN_PCT=1
# The same share among lines that start on the game's last three rows. Range 0.18 to 1.01%.
CANARY_SHORT_END_LINE_WARN_PCT=3
# (e) rows before the final position without an eval, in percent. Range 0 on every day but
# 2026-12-06 (0.05%, a real WARN).
CANARY_MISSING_EVAL_WARN_PCT=0
# (f) games whose count columns differ from their flaw rows, and games with moves whose
# count columns are NULL, in percent. 0 on every day but 2026-12-06 (one and two games).
CANARY_COUNT_MISMATCH_WARN_PCT=0
CANARY_NULL_COUNT_WARN_PCT=0
# (g) opening-cache rows with a disagreement, with two or more, and with an empty eval,
# best move or line, in percent of the rows touched. Range 0 to 0.37%, 0 to 0.02% and 0 on every
# day. The write path can insert a row without a line and heal it later, so not zero
# tolerance; the floor is 500 rows, where one row is 0.2%.
CANARY_CACHE_DISAGREE_WARN_PCT=1
CANARY_CACHE_REPEAT_DISAGREE_WARN_PCT=0.25
CANARY_CACHE_EMPTY_WARN_PCT=0.25
# (h) structural import defects (no positions, ply count, ply gaps, phase, SAN) as a
# count per platform, and missing fields (clocks, clock gaps, bucket, rating, ECO) in
# percent. Reading 0 everywhere on the day; over 14 days 0.05% of chess.com games have no
# ECO. Lichess games against an anonymous player have no rating and are left out: one
# trainer's import of 378 such games warned on 2026-12-16.
# Clocks are judged on games played in the last CANARY_CLOCK_MAX_AGE_DAYS days only.
CANARY_IMPORT_STRUCTURE_WARN_COUNT=0
CANARY_IMPORT_FIELD_WARN_PCT=5
CANARY_CLOCK_MAX_AGE_DAYS=365
# (i) fill rates, in percent of the rows where a value is due.
# Rows a correct write cannot produce (eval on the final row, cp and mate together): 0.
CANARY_IMPOSSIBLE_ROW_WARN_PCT=0
# Games with moves without accuracy or ACPL: 0 to 0.71%.
CANARY_NULL_ACCURACY_WARN_PCT=3
# Games completed in the window that still wait for a Maia or facepalm pass: 0 to 0.02%
# (only games completed in the last minute or two wait). The games waiting for the blob
# pass are shown, not judged: that pass draws games by lottery, so an import burst leaves
# hours of backlog while it runs at full speed (2026-12-09: 1,441 of 4,908 waiting, with
# about 300 games stamped an hour). Canary r judges whether that pass has stopped.
CANARY_PENDING_PASS_WARN_PCT=5
# Flaws without a stored line on the flaw row or the row after: 0 to 0.20% (0.53% on
# 2026-12-05 was DATA-GAPS #23).
CANARY_MISSING_LINE_WARN_PCT=0.5
# Line blobs NULL after the blob pass: 0 on every day. Line blobs `[]`: 0 to 0.13% (a last
# move into a drawn position is `[]` by right); 1.1% on 2026-12-16 was DATA-GAPS #32, one
# fat game that the old 1% threshold only just caught.
CANARY_NULL_BLOB_WARN_PCT=0.25
CANARY_EMPTY_BLOB_WARN_PCT=0.5
# Walkable lines WITH a tactic tag (a minimum). Engine games: missed 6.6 to 8.7%, allowed
# 18.0 to 21.0%. Lichess-eval games run lower and move more from day to day: missed 4.3 to
# 8.2%, allowed 13.2 to 19.2%, so they have their own minimums.
CANARY_MISSED_TAGGED_MIN_PCT=4
CANARY_ALLOWED_TAGGED_MIN_PCT=13
CANARY_LICHESS_MISSED_TAGGED_MIN_PCT=2
CANARY_LICHESS_ALLOWED_TAGGED_MIN_PCT=9
# tempo NULL although the move has a clock: 0 to 0.47% (1.46% on 2026-12-04).
CANARY_NULL_TEMPO_WARN_PCT=3
# Maia columns NULL with both sides rated: 0 to 0.41%. Material columns NULL on a blunder:
# 0.07 to 0.65%.
CANARY_NULL_MAIA_WARN_PCT=1
CANARY_NULL_MATERIAL_WARN_PCT=2
# (j.1) mean eval after Black's moves minus after White's, in cp (a minimum). Range +32 to +56.
CANARY_EVAL_GAP_MIN_CP=15
# (j.2) flaws by White among all flaws, in percent (a band). Range 48.5 to 51.1%;
# the band is three standard deviations at the floor of 1,000 flaws.
CANARY_WHITE_FLAW_SHARE_MIN_PCT=45
CANARY_WHITE_FLAW_SHARE_MAX_PCT=55
# (j.3) the eval before the last move agrees with the result, in percent (minimums).
# Range 95.0 to 99.1% of resignations, 100% of checkmates on every day.
CANARY_RESIGN_EVAL_AGREE_MIN_PCT=87
CANARY_MATE_EVAL_AGREE_MIN_PCT=99
# Canaries k, l and m (Phase 275): values that must agree with each other, on the games of
# the day and on a daily slice of all analysed games. Checked against the 12 readings of
# 2026-12-07 to 2026-12-18 in the same reset.
# One in this many analysed games is in the day's "older" sample (id modulo, the slice
# moves on by one a day). 1.13M analysed games on 2026-12-06: about 2,300 a day, and every
# game comes round in 500 days. An old game is read cold, 4.6 ms and about 136 kB of pages
# a game on prod: 2,277 games took 10.5 s and pass about 310 MB through the 2 GB of
# shared_buffers. Time allows far more (the owner's budget for the canary section is 300 s
# since 2026-12-06); the cache is what keeps this from being one in 100.
CANARY_SAMPLE_MODULUS=500
# The classifier's rule, repeated in the SQL of canary k. These five are NOT thresholds:
# they must equal LICHESS_K (app/services/eval_utils.py) and MISTAKE_DROP, BLUNDER_DROP,
# MATE_LADDER_LOPSIDED_CP and MATE_LADDER_DECIDED_CP (app/services/flaws_service.py).
# tests/test_health_canaries_consistency.py fails when they drift.
CANARY_FLAW_ES_K=0.00368208
CANARY_FLAW_MISTAKE_DROP=0.10
CANARY_FLAW_BLUNDER_DROP=0.15
CANARY_FLAW_MATE_LOPSIDED_CP=700
CANARY_FLAW_MATE_DECIDED_CP=999
# The import's clamps on a PGN eval (EVAL_CP_MAX_ABS and EVAL_MATE_MAX_ABS in
# app/services/zobrist.py), repeated in canary m. Held by the same test.
CANARY_PGN_EVAL_CP_CLAMP=10000
CANARY_PGN_EVAL_MATE_CLAMP=200
# (k) flaws the stored evals imply and no flaw row, flaw rows the evals do not imply, and
# flaw rows with another severity, in percent. Reading 0 of 20,269 for all three.
CANARY_FLAW_EVAL_MISMATCH_WARN_PCT=0
# The same on the older sample, as a share of its games: old games hold known leftovers
# (7 of 2,045 sampled engine games, 0.34%, all analysed in June 2026; 4 of 2,013 on the
# first day at one in 500). 0 on every day since their repair (DATA-GAPS #26); the
# lichess-eval slice is about 200 games, so one game there is 0.5%.
CANARY_SAMPLE_FLAW_EVAL_GAMES_WARN_PCT=1
# (l) mate tags without the mate score or the depth it gives, in percent. Reading 0 of
# 1,436 allowed and 0 of 573 missed tags, and 0 of about 2,000 in the older sample. Judged
# for engine games only: in a lichess-eval game the score is lichess's and the line is
# ours, so those two lines print info.
CANARY_MATE_TAG_MISMATCH_WARN_PCT=0
# The same on the older sample. Old games hold a known leftover (DATA-GAPS #27: the line
# was searched again after the eval, so a correct mate tag sits on a centipawn score):
# 3 of 3,833 missed tags in a 1-in-50 slice on 2026-12-08, about 0.08%. At zero tolerance
# one such tag among the day's ~400 sampled missed tags warned every few mornings. The
# incidents this line is for ran at 4 to 6% of tags (#19, #21).
CANARY_SAMPLE_MATE_TAG_MISMATCH_WARN_PCT=1
# The cap on a stored engine line (PV_CAP_PLIES in app/services/engine.py), used by canary l
# to tell a whole mate line from one cut at the cap. NOT a threshold, held by the same test.
CANARY_LINE_CAP_PLIES=12
# Flaws that walk into a forced mate WITH a mate tag (a minimum). Reading 81% (engine)
# and 76% (older engine). Judged from CANARY_MIN_RESULT_GAMES such flaws on: that floor
# is reused here as a count of flaws, not of games.
CANARY_MATE_TAGGED_MIN_PCT=60
# (m) PGN evals of lichess-eval games that differ from the stored eval, in percent, and
# games whose PGN gives no eval or another number of moves than the game has. Reading 0 of
# 301,595 evals and 0 of 4,085 games over seven days, both sides clamped.
CANARY_PGN_EVAL_MISMATCH_WARN_PCT=0
# Lichess-eval lines of the position-row block (Phase 275). Missing evals have their own
# value. Since release #555 our evals fill the rows lichess left empty: 0 on every day
# since. 0.07% on 2026-12-10 was DATA-GAPS #31 and passed the old 0.2%. Judged from
# CANARY_MIN_EVAL_ROWS rows on, where one row is 0.005%.
CANARY_LICHESS_MISSING_EVAL_WARN_PCT=0.03
# (n) game rows whose columns cannot go together, in percent of all games. Reading 0 of
# 1,171,919 on every line.
CANARY_IMPOSSIBLE_GAME_WARN_PCT=0
# (n) a game without the full-eval stamp counts as analysed before when at least this share
# of its rows before the final-position eval hold an eval. NOT a threshold on a share that
# is printed: it separates a game waiting for another round from a game the full pass
# never reached. A failed round leaves holes on 20 to 44% of the rows (six dev games), and
# a lichess analysis stops at ply 200, so a waiting game can be far from complete. A game
# the full pass never reached holds the few entry evals: of 6,556 sampled prod games
# without the stamp, one holds evals on 10% of its rows or more (2026-12-06).
CANARY_ANALYSED_MIN_EVAL_PCT=25
# The time-control rule of parse_time_control (app/services/normalization.py): below 180 s
# bullet, below 600 s blitz, up to 1800 s rapid, else classical. NOT thresholds, held
# against the function by tests/test_health_canaries_game_rows.py.
CANARY_TC_BULLET_BELOW_S=180
CANARY_TC_BLITZ_BELOW_S=600
CANARY_TC_RAPID_UP_TO_S=1800
# (o) lichess games imported with an eval in the PGN and no lichess-eval stamp, in percent.
# Reading 0 of 13,585 lichess games in seven days.
CANARY_PGN_EVAL_UNSTAMPED_WARN_PCT=0
# (r) the blob pass has stopped: games have waited for their line blobs for more than
# CANARY_BLOB_STALL_HOURS while it stamped fewer than CANARY_BLOB_STALL_MIN_STAMPS games
# in that time. Reading on 2026-12-09, during a 7,000-game import: 1,510 games waiting for
# more than 2 h, 584 stamped in 2 h. Every waiting game is a finding once nothing moves.
CANARY_BLOB_STALL_HOURS=2
CANARY_BLOB_STALL_MIN_STAMPS=20
# Offsite DB backup (Phase 265). One missed night is a WARN, two are a FAIL.
BACKUP_CONF="${BACKUP_CONF:-$HOME/.config/flawchess/backup.conf}"
BACKUP_WARN_HOURS=26
BACKUP_FAIL_HOURS=50
BACKUP_FUTURE_TOLERANCE_HOURS=-1
BACKUP_MONTHLY_GRACE_DAY=2
RESTORE_DRILL_MARKER="${XDG_STATE_HOME:-$HOME/.local/state}/flawchess/last-restore-drill"
RESTORE_DRILL_MAX_DAYS=35
SECONDS_PER_HOUR=3600
SECONDS_PER_DAY=86400

cd "$(dirname "$0")/.."

# bin/morning_health_check.sh sets HEALTH_CHECK_SNAPSHOT to a file under temp/health/
# (gitignored), and the full output is appended there. It is a log to read the daily canary
# values back from when their thresholds are reset (Phase 272 AC-12): no verdict is ever
# taken from it, and a run by hand writes no file.
# The script runs itself through a pipe for that: a `>(tee)` redirection is not waited
# for at exit, and a reader that stops at the script's exit could lose the last lines.
if [ -n "${HEALTH_CHECK_SNAPSHOT:-}" ] && [ -z "${HEALTH_CHECK_IN_SNAPSHOT:-}" ]; then
  HEALTH_CHECK_IN_SNAPSHOT=1 bin/health_check.sh 2>&1 | tee -a "$HEALTH_CHECK_SNAPSHOT"
  exit "${PIPESTATUS[0]}"
fi

section() { printf '\n## %s\n' "$1"; }

section "Check time"
date -u +"%Y-%m-%dT%H:%M:%SZ (UTC)"

section "Public endpoints"
for url in "$SITE/" "$SITE/api/health" "$ANALYTICS/script.js"; do
  printf '%s -> %s\n' "$url" \
    "$(curl -s -o /dev/null -m "$CURL_TIMEOUT_S" -w 'HTTP %{http_code}, %{time_total}s' "$url" || echo 'curl failed')"
done
printf 'health body: %s\n' "$(curl -s -m "$CURL_TIMEOUT_S" "$SITE/api/health" | head -c 300)"

section "Security headers"
headers=$(curl -sI -m "$CURL_TIMEOUT_S" "$SITE/" | tr 'A-Z' 'a-z')
for h in $SECURITY_HEADERS; do
  if grep -q "^$h:" <<<"$headers"; then echo "PASS $h"; else echo "MISSING $h"; fi
done

section "TLS certificates (days left)"
origin_ip=$(ssh -G "$SSH_HOST" 2>/dev/null | awk '/^hostname /{print $2}')
for target in "edge:flawchess.com" "origin:$origin_ip"; do
  label=${target%%:*}
  host=${target#*:}
  end=$(echo | timeout "$CURL_TIMEOUT_S" openssl s_client -servername flawchess.com -connect "$host:443" 2>/dev/null \
    | openssl x509 -noout -enddate 2>/dev/null | cut -d= -f2)
  if [ -n "$end" ]; then
    echo "$label ($host): expires $end, $(( ($(date -d "$end" +%s) - $(date +%s)) / 86400 )) days left"
  else
    echo "$label ($host): could not read certificate"
  fi
done

section "Deployed commit"
expected=$(git ls-remote origin refs/heads/production 2>/dev/null | cut -c1-12)
deployed=$(ssh -T -o ConnectTimeout=10 "$SSH_HOST" 'git -C /opt/flawchess rev-parse HEAD' 2>&1 | cut -c1-12)
echo "origin/production: $expected"
echo "server HEAD:       $deployed"

section "GitHub"
echo "Latest CI runs on main:"
gh run list -R "$REPO" --workflow=ci.yml --branch main --limit 3 \
  --json conclusion,status,event,createdAt,headSha \
  --jq '.[] | "  \(.createdAt) \(.event) \(.headSha[:9]) \(.status) \(.conclusion)"' 2>&1
echo "Open Renovate PRs:"
gh pr list -R "$REPO" --author "app/renovate" --state open \
  --json number,title,createdAt,autoMergeRequest,statusCheckRollup \
  --jq '.[] | "  #\(.number) opened \(.createdAt[:10]) automerge=\(.autoMergeRequest != null) checks=\([.statusCheckRollup[]? | .conclusion // .status] | unique | join(",")) | \(.title)"' 2>&1

# Reads B2 with the read-only key on this PC, not through the server: the
# server must not be able to vouch for its own backups. Backups expire by age
# in B2, so a dead cron that nobody notices empties the daily bucket in two
# weeks; this probe is what notices. Only folders with a manifest count as
# backups (see bin/backup_lib.sh).
backup_section() {
  local stamps newest age_h month drill_ts drill_days
  if ! command -v rclone >/dev/null || [ ! -r "$BACKUP_CONF" ]; then
    echo "WARN not configured on this machine (rclone or $BACKUP_CONF missing), see docs/restore-runbook.md"
    return
  fi
  source bin/backup_lib.sh
  # Bound every rclone call: with the defaults an unreachable B2 retries for
  # many minutes and would stall the whole health check.
  export RCLONE_RETRIES=1 RCLONE_LOW_LEVEL_RETRIES=2 RCLONE_CONTIMEOUT=10s RCLONE_TIMEOUT=30s
  backup_load_conf "$BACKUP_CONF" || return
  if ! stamps=$(backup_list_stamps "$DAILY_REMOTE"); then
    echo "FAIL could not list $DAILY_REMOTE"
    return
  fi
  newest=$(tail -1 <<<"$stamps")
  if [ -z "$newest" ]; then
    echo "FAIL no complete daily backup in $DAILY_REMOTE"
  else
    age_h=$(( ($(date +%s) - $(backup_stamp_epoch "$newest")) / SECONDS_PER_HOUR ))
    # The age comes from the folder name. A name in the future (clock skew, or
    # a planted folder) would otherwise read as fresh forever.
    if [ "$age_h" -lt "$BACKUP_FUTURE_TOLERANCE_HOURS" ]; then
      echo "FAIL newest daily backup $newest is dated in the future"
    elif [ "$age_h" -ge "$BACKUP_FAIL_HOURS" ]; then
      echo "FAIL newest daily backup $newest is ${age_h}h old (limit ${BACKUP_FAIL_HOURS}h)"
    elif [ "$age_h" -ge "$BACKUP_WARN_HOURS" ]; then
      echo "WARN newest daily backup $newest is ${age_h}h old (expected under ${BACKUP_WARN_HOURS}h)"
    else
      echo "PASS newest daily backup $newest is ${age_h}h old"
    fi
    echo "complete daily backups: $(wc -l <<<"$stamps")"
    rclone cat "$DAILY_REMOTE/$newest/$BACKUP_MANIFEST_NAME" 2>&1 | sed 's/^/  /'
  fi

  month=$(date -u +%Y-%m)
  if ! stamps=$(backup_list_stamps "$MONTHLY_REMOTE"); then
    echo "FAIL could not list $MONTHLY_REMOTE"
  elif grep -q "^$month-" <<<"$stamps"; then
    echo "PASS monthly backup for $month present ($(grep -c . <<<"$stamps") monthly backups in total)"
  elif [ "$(date -u +%-d)" -ge "$BACKUP_MONTHLY_GRACE_DAY" ]; then
    echo "WARN no monthly backup for $month yet"
  else
    echo "PASS no monthly backup for $month yet (expected by day $BACKUP_MONTHLY_GRACE_DAY)"
  fi

  if [ -r "$RESTORE_DRILL_MARKER" ]; then
    drill_ts=$(cut -d' ' -f1 "$RESTORE_DRILL_MARKER")
    drill_days=$(( ($(date +%s) - $(date -d "$drill_ts" +%s)) / SECONDS_PER_DAY ))
    if [ "$drill_days" -gt "$RESTORE_DRILL_MAX_DAYS" ]; then
      echo "WARN last restore drill was $drill_days days ago ($(cat "$RESTORE_DRILL_MARKER")); run bin/restore_drill.sh"
    else
      echo "PASS last restore drill $drill_days days ago ($(cat "$RESTORE_DRILL_MARKER"))"
    fi
  else
    echo "WARN no restore drill recorded on this machine; run bin/restore_drill.sh"
  fi
}

section "Offsite DB backup (Backblaze B2)"
# Subshell: a broken config file must not end the whole health check.
( backup_section ) || echo "FAIL the backup check aborted (see the error above; broken $BACKUP_CONF?)"

section "Server (via ssh)"
# Everything below runs on the server and only reads. sudo is needed for the
# unattended-upgrades log, the kernel journal and dpkg --audit.
# The canary SQL (bin/health_canaries.sql) is read from this checkout and spliced into the
# server's read-only psql input: the remote script is the head below, the file, and the
# two closing lines. Every CANARY_* constant is passed along, quoted for the remote shell,
# so the file's ${CANARY_...} placeholders expand there like the other variables do.
canary_env=""
for name in $(compgen -v CANARY_); do
  canary_env+="$(printf '%s=%q ' "$name" "${!name}")"
done
{
cat <<'REMOTE'
set -uo pipefail
cd /opt/flawchess
sub() { printf '\n### %s\n' "$1"; }

sub "Boot and load"
echo "booted: $(uptime -s) UTC ($(uptime -p))"
uptime | sed 's/.*load average/load average/'
if [ -f /var/run/reboot-required ]; then
  echo "REBOOT REQUIRED since $(stat -c %y /var/run/reboot-required | cut -d. -f1) for: $(sort -u /var/run/reboot-required.pkgs 2>/dev/null | tr '\n' ' ')"
else
  echo "no reboot pending"
fi

sub "Unattended upgrades (last 2 days)"
log=/var/log/unattended-upgrades/unattended-upgrades.log
sudo grep -E "^($(date -u +%F)|$(date -u -d yesterday +%F))" "$log" \
  | grep -E " (INFO|WARNING|ERROR|CRITICAL) " \
  | grep -vE "Initial (blacklist|whitelist)|Allowed origins|dry-run|Starting unattended" | tail -15
echo "dpkg --audit: $(sudo dpkg --audit 2>&1 | head -5 | tr '\n' ' ')"
echo "pending upgradable packages: $(apt list --upgradable 2>/dev/null | tail -n +2 | wc -l)"

sub "systemd failed units"
systemctl --failed --no-legend --plain || true

sub "Disk, memory"
df -h / | tail -1
free -m | sed -n '1,3p'

sub "Kernel OOM kills (24h)"
sudo journalctl -k --since "-24h" --no-pager 2>/dev/null | grep -iE "out of memory|oom-kill|killed process" | tail -5 || true
echo "(end)"

sub "Containers"
docker compose ps -a --format '{{.Service}}\t{{.State}}\t{{.Status}}'
for c in $(docker compose ps -aq); do
  docker inspect --format '{{.Name}} restarts={{.RestartCount}} oom_killed={{.State.OOMKilled}} started={{.State.StartedAt}}' "$c"
done
echo "docker live-restore: $(docker info --format '{{.LiveRestoreEnabled}}')"

sub "Last DB backup run (journal, 26h)"
sudo journalctl -t flawchess-backup --since "-26h" --no-pager -o cat 2>/dev/null | tail -12
echo "(end)"

sub "Backend log warnings/errors (docker keeps only ~1h; Sentry is the source of truth)"
docker compose logs --since 24h --no-color backend 2>&1 | grep -E "WARNING|ERROR|CRITICAL|Traceback" | tail -10
echo "(end)"

sub "Database (read-only)"
docker compose exec -T db sh -c 'PGOPTIONS="-c default_transaction_read_only=on" psql -X -q -U "$POSTGRES_USER" -d "$POSTGRES_DB" -A -F " | " -P footer=off' <<SQL
\echo [size]
SELECT pg_size_pretty(pg_database_size(current_database()));
\echo [connections by state]
SELECT coalesce(state, 'background') AS state, count(*) FROM pg_stat_activity WHERE datname = current_database() GROUP BY 1 ORDER BY 2 DESC;
\echo [queries running > ${LONG_QUERY_MIN} min]
SELECT pid, date_trunc('second', now() - query_start) AS running, state, left(regexp_replace(query, '\s+', ' ', 'g'), 120)
FROM pg_stat_activity
WHERE backend_type = 'client backend' AND state <> 'idle' AND now() - query_start > interval '${LONG_QUERY_MIN} minutes';
\echo [imports stuck > ${STUCK_IMPORT_HOURS} h]
SELECT platform, status, count(*) FROM import_jobs
WHERE status IN ('pending', 'in_progress') AND started_at < now() - interval '${STUCK_IMPORT_HOURS} hours' GROUP BY 1, 2;
\echo [imports last 24h by status]
SELECT platform, status, count(*) FROM import_jobs WHERE started_at > now() - interval '24 hours' GROUP BY 1, 2 ORDER BY 1, 2;
\echo [failed import messages last 24h]
SELECT left(error_message, 150), count(*) FROM import_jobs
WHERE status = 'failed' AND started_at > now() - interval '24 hours' GROUP BY 1 ORDER BY 2 DESC LIMIT 5;
\echo [analysis backlog: pending | waiting > ${WORKER_QUIET_HOURS} h]
-- Mirrors the lease lanes: explicit eval_jobs (tier 1), import-time entry evals (/entry-lease),
-- and tier 3's two branches (app/services/eval_queue_service.py _claim_tier3_derived).
-- The tier-4 blob and best-move backfills are open-ended lotteries, so they never count.
-- The "waiting" column ignores fresh imports workers have not had time to pick up yet.
SELECT 'explicit eval jobs' AS lane, count(*) AS pending,
       count(*) FILTER (WHERE created_at < now() - interval '${WORKER_QUIET_HOURS} hours') AS waiting
FROM eval_jobs WHERE status = 'pending'
UNION ALL
SELECT 'entry evals', count(*), count(*) FILTER (WHERE imported_at < now() - interval '${WORKER_QUIET_HOURS} hours')
FROM games WHERE evals_completed_at IS NULL
UNION ALL
SELECT 'full evals (non-guest)', count(*),
       count(*) FILTER (WHERE g.imported_at < now() - interval '${WORKER_QUIET_HOURS} hours')
FROM games g JOIN users u ON u.id = g.user_id
WHERE g.full_evals_completed_at IS NULL AND g.lichess_evals_at IS NULL AND NOT u.is_guest
UNION ALL
SELECT 'lichess-eval PV', count(*), count(*) FILTER (WHERE imported_at < now() - interval '${WORKER_QUIET_HOURS} hours')
FROM games WHERE full_pv_completed_at IS NULL AND lichess_evals_at IS NOT NULL;
\echo [remote workers seen in the last 7 days]
SELECT worker_id, last_ip, date_trunc('minute', now() - last_seen) AS last_seen_ago FROM worker_heartbeats
WHERE last_seen > now() - interval '7 days' ORDER BY last_seen DESC;
\echo [data canaries: bin/health_canaries.sql, the runtime of each block follows it]
\timing on
REMOTE
cat bin/health_canaries.sql
printf '%s\n' 'SQL'
} | ssh -T -o ConnectTimeout=10 "$SSH_HOST" \
  "LONG_QUERY_MIN=$LONG_QUERY_MIN STUCK_IMPORT_HOURS=$STUCK_IMPORT_HOURS WORKER_QUIET_HOURS=$WORKER_QUIET_HOURS $canary_env bash -s"
echo "(ssh exit ${PIPESTATUS[1]})"
