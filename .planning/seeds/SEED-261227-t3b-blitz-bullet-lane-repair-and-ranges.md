---
id: SEED-261227-t3b
status: in progress (owner's word 2026-12-28, bullet first)
planted: 2026-12-27
planted_during: the flaw-zone refresh after the bullet tranche (Phase 252 follow-up, 252-11-SUMMARY)
trigger_when: the owner promotes it. Best at a time when the worker fleet is idle on prod for about a week
scope: one small phase, benchmark DB only, no prod data. A tranche option for two repair scripts, about a week of unattended machine time, then a refit of the tactic ranges (blitz and bullet get their own) and of the flaw ranges
---

# SEED-261227-t3b: Repair the blitz and bullet benchmark games, then give them their own tactic ranges

## Why

- **Blitz and bullet players are judged against rapid.** The "typical range" of a tactic in Library Stats comes from
  classical and rapid games only (`ZONE_TC_FOR` in `flaw_delta_zones.py`). For bullet that range looks too narrow, see
  the preview.
- **The data to fix it exists, but has two known defects.** Both benchmark tranches are fully analysed (bullet since
  2026-12-27). The repairs of DATA-GAPS #18 and #20 read their lane from `FULL_ANALYSIS_TRANCHES`, which lists
  classical and rapid only, so they never touched blitz or bullet.

## The two defects (measured on the benchmark DB, 2026-12-27)

| | Blitz | Bullet | Rapid, classical (repaired) |
|---|---|---|---|
| Lane games fully analysed | 98,422 | 99,325 | 95,537 and 50,682 |
| **#18 short lines**: games analysed before 2026-11-13 | 98,422 (all) | 42,718 | 0 left |
| ... flaws whose missed line has one node | 20.6% | 18.0% (newer games 0.5%) | 0.6% to 0.7% |
| ... games with at least one such line | 80% | 78% (newer games 12%) | 11% to 12% |
| **#20 lease skips**: engine games from 2026-07-03 to 2026-12-02 | 74,494 | 51,060 | 0 left |
| ... of those, games with a move that was never searched | 92% | 95% | 0% |
| ... of those, games with a flaw on the middlegame entry move | 0.0% | 0.0% (newer games 14%) | 15% to 17% |

Samples: 1 in 25 games for the line shares, 1 in 100 for the lease rows.

**#20 also reaches the flaw ranges** refit on 2026-12-27, because they count these games. In classical and rapid the
repair added 0.28 flaws per affected game net (about 7 per game), for both players alike. **The effect on the
flaw ranges is small** (measured 2026-12-27): with all entry-move flaws removed from 970 healthy bullet player cells, as if
every game had the defect, the main half-widths change by -5.7% to +3.4%. Only about a third of the blitz and bullet games in
the ranges have it, so the real shift is about 2% at most (about 0.01 on a bullet blunder range of 0.68). Not covered: flaws the
defect booked on the next move, and blitz itself. Refit after the repair anyway.

## Preview: what own ranges would look like

Half-widths per 100 games (IQR/2), read-only run of 2026-12-27, the 9 tactics that have a range today:

| Tactic | Bullet, all | Blitz, all | Rapid, all | Bullet, healthy games | Rapid, thinned |
|---|---|---|---|---|---|
| Fork, missed | 2.82 | 2.28 | 2.26 | 3.50 | 2.90 |
| Fork, allowed | 4.50 | 3.57 | 3.63 | 4.88 | 4.72 |
| Pin, missed | 1.71 | 1.43 | 1.59 | 2.02 | 1.93 |
| Pin, allowed | 2.18 | 2.14 | 2.50 | 2.99 | 2.83 |
| Discovered attack, allowed | 1.15 | 1.08 | 1.29 | 1.79 | 1.82 |
| **Hanging piece, missed** | 3.00 | 2.00 | 1.44 | **3.75** | **1.93** |
| **Hanging piece, allowed** | 6.12 | 4.09 | 4.01 | **7.11** | **4.94** |
| **Mate, missed** | 5.00 | 3.63 | 3.50 | **5.82** | **4.06** |
| **Mate, allowed** | 12.00 | 9.31 | 9.53 | **12.88** | **10.20** |

- Compare the last two columns with each other: both have about 57 games per player, and fewer games alone widen a
  range. "Healthy" are bullet games analysed from 2026-11-13 on; "all" is up to 100 games per player.
- **Bullet differs where it should:** hanging pieces and mates are 1.3 to 1.9 times as wide as in rapid. Forks, pins
  and discovered attacks are about the same.
- **Blitz is close to rapid**, except missed hanging pieces (2.00 against 1.44).
- The "all" values of bullet and blitz still carry the short lines, which hide tactics. Expect them to grow somewhat.
- More tactics may pass the 50% floor in blitz or bullet (skewer, trapped piece, attraction), so the list of 9 can change.
- Expect few changed verdicts: a coloured gap also needs statistical significance. In the flaw refit 55 of 58 coloured
  gaps stayed.

Scripts: `temp/bullet-flaw-zones/tactic_preview.py` and `tactic_preview_thin.py` (gitignored, main checkout).

## Work

0. **First: the benchmark DB in Phase 290's packed line format** (290 `UAT.md` L-1). The scripts on `main` do not run on the
   JSONB columns.
1. **Tranche option for both scripts. Done 2026-12-28** as scope values: `--scope lane-bullet` and `--scope lane-blitz`. The
   scope was already part of every state file name, so nothing else had to change. Reasons, as planned: `repair_lease_skips.py` and `repair_short_lines.py` take the lane from
   `FULL_ANALYSIS_TRANCHES`. Do NOT add the tranches to the constant first: §5
   reads it too and would count unrepaired games.
   The finished `benchmark-lane` work lists and cursors in `temp/line-repair/` and `temp/lease-repair/` must not be reused, or
   a run would stop at once with nothing done.
2. **Lease repair first** (`repair_lease_skips.py census`, `repair`, `check`). It adds and removes flaws, and new flaws
   can start on a short line that step 3 then finds. The other order hides games from the census: that is how
   DATA-GAPS #28 arose.
3. **Line repair** (`repair_short_lines.py repair`, pilot first), then `feed` for the fleet, then the `node0` dry run.

   **Bullet, 2026-12-28:** lease repair done (48,415 games, recount 0, check PASS), line repair done (148,664 lines,
   0 failed, 6 h 47 min for both runs), feed handed over in full (36,696 games, 176,256 lines) and draining on the fleet
   together with about 17,000 games from the lease repair. The feed runs with `--batch-games 5000 --low-water 100000`:
   its rate gate counts fed games only, and a small window among those 17,000 would have tripped it. Small windows
   protect prod users from missing lines, which does not matter here. `node0` dry run still open.
4. **Full retag** of the benchmark DB (`retag_flaws.py`).
5. **Refit §5**: add blitz and bullet to `FULL_ANALYSIS_TRANCHES`, one run, then the tactic ranges, the flaw ranges
   again, the test pins, the diff gate, the report and the skill reference. Remove `ZONE_TC_FOR` if every time control has its own
   entry. `temp/bullet-flaw-zones/` has the scripts of the last refit (`run.sh`, `apply_refit.py`, `build_report.py`).
6. Close the open benchmark part in DATA-GAPS #18 and #20, and take a new dump afterwards (one from before the repair:
   `temp/benchmark-dump/`).

## Expected machine time (scaled from the classical and rapid runs)

| Step | Then | Now |
|---|---|---|
| Lease repair, one machine, 8 engines | 84,422 games in 10 h | 125,554 games, about 15 h |
| Line repair, one machine, 8 engines | 146,219 games in 36 h | 141,140 games, about 35 h |
| Feed, worker fleet | 124,823 games in 155 h | about 112,000 games, about 6 days |

The fleet only takes benchmark work when prod is idle: the last feed did 7 games in 6 hours while a prod pass held the
fleet. The benchmark backend on :8001 must run current code during the feed.

**Order and overlap.** A game must be through steps 2 and 3 before the fleet rebuilds its lines, but the tranche need not
be:

- **Line repair and feed can overlap.** `feed` never passes the repair cursor (`_feed_fence`) and waits when it catches up.
  The line repair did about 4,000 games an hour, the fleet about 800.
- **Lease repair before line repair, per tranche.** No code enforces this order per game, so finish the lease repair of a
  tranche before its line repair starts.
- **Bullet first**, then blitz: the fleet can start after about 6 hours, and bullet, where the visible gain is, is done
  first.

| | One after another | Overlapping |
|---|---|---|
| Both tranches | 8 to 9 days | about 7 days |
| Bullet only | about 3 days | 2 to 2.5 days |

This includes about 2 hours for the retag and about 2 hours of work. The fleet worker on the script's machine stays stopped while
the script runs. The script resumes from its cursor, so it can also run only at night.

**Considered: the fleet alone.** Workers can only analyse whole games, so the affected games would have to be stamped
unanalysed and done again in full. Not recommended:

| | Script, then fleet | Fleet only |
|---|---|---|
| Engine searches in steps 2 and 3 | about 0.7M | about 10M |
| Both tranches | about 7 days | about 2 months (153,197 games) |
| Bullet only | 2 to 2.5 days | 3 to 4 weeks (54,775 games) |

- Fleet-only times use the average of 2026-12-08 to 12-26, about 2,270 benchmark games a day.
- Games waiting for re-analysis drop out of §5, so no clean refit until the end.
- Re-analysis is meant to keep stored line blobs, so the short ones would have to be cleared first (read in the code, not tested).
- A worker lane for single positions would need a server change and a worker release, too much for about 50 hours of script.

## Decisions for the owner

1. **Which games to repair.** Recommendation since 2026-12-28: bullet only. Cleaning the flaw ranges was the reason for blitz,
   and the measured effect there is about 2% at most. Blitz tactics are close to rapid. Bullet runs first in any case, so
   blitz can still be decided when bullet is done.
   - *Both tranches*: about 7 days instead of 2 to 2.5.
   - *Bullet only*: about a third of the machine time and most of the visible gain. Blitz keeps reading rapid.
   - *No repair*: fit bullet on the games analysed since 2026-12-03 only (no defect, 43,331 games). Free, but
     fewer games per player make the ranges wider than they should be.
2. **One tactic range per time control, or a shared one.** Today classical and rapid share one, because their averages do
   not differ. Recommendation: one each, like the flaw ranges (rule B, 2026-10-14). A shared range would hide the bullet
   difference above.

## Acceptance ideas

- After the repair: one-node missed lines under 1% in every tranche, no unsearched moves in blitz and bullet, and a
  middlegame-entry flaw share in line with the moves around it.
- `check` of the lease repair passes with its control group unchanged; the feed gates pass.
- `test_chapter5_diff.py` green on the refit data; `tactic_delta_zone()` returns an own range for blitz and bullet.
- Library Stats checked in the running app with a bullet account; the owner sees the final ranges before the merge.
