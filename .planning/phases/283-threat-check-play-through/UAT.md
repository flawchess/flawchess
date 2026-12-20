# Phase 283 UAT: owner and time legs

The browser run of the build is in `SUMMARY.md` (AC-15, AC-17, AC-18, AC-20). What stays open after
the merge:

## L-1 The average Score % of the first full week (AC-16, a time leg)

Read on or after Monday 2026-12-28, for the UTC week 2026-12-21 to 2026-12-27 (the leaderboard's
week). On prod:

```sql
SELECT count(DISTINCT s.user_id)                                    AS users,
       count(*)                                                     AS sequences,
       sum(w.points_scored)                                         AS scored,
       sum(w.points_possible)                                       AS possible,
       round(100.0 * sum(w.points_scored) / sum(w.points_possible), 1) AS score_pct
FROM threat_check_session_windows w
JOIN threat_check_sessions s ON s.id = w.session_id
WHERE w.outcome IS NOT NULL
  AND w.ended_at >= '2026-12-21' AND w.ended_at < '2026-12-28';
```

Baseline before the phase (2026-12-17 to 2026-12-20): 44.5% (1,614 of 3,629 points, 390 sequences,
30 users). Estimate for play-through: 66 to 69%.

Decision rule:

- 60 to 75%: the target is met, nothing to do.
- below 60%: open SEED-261220-s7t (the subtle-threat regrade, estimated at about +8 points).
- above 75%: the owner decides (leave it, or make the content harder).

Read the per-user spread too (median and quartiles of users with at least 6 sequences): the
estimate was a median of 65% with quartiles 61 and 77, and 3 of 26 users below 50%.

## L-2 Score gaming, the owner's verdict (AC-14, D-15)

`reports/threat-check/score-gaming-2026-12-20.md`: played through, "always the most valuable
capture" scores 50.5 to 60.8% on the dev pool (285 sequences; before: 21.1 to 22.6%), "always No
threat" 13.7 to 24.0% (before: 10.2 to 12.4%). The range is the better-move point never earned
against always earned. The owner was shown the numbers twice on 2026-12-20 and ordered the close
and the deploy without a word on the Score % board, so the board stays published as it is. Open
as a question, not as a blocker: read it against the real spread of L-1. If a real trainer near
the bottom of the board sits close to 55%, the board no longer separates looking from not looking
there, and the subtle-threat regrade (which takes points away from "always capture") gains a
second reason.

## L-3 The pace on a phone (owner device)

The badge and the 1.2 s hold were checked on a desktop viewport only. On the owner's phone: does
the feedback between two questions now read comfortably, and does the coin not run into the next
move's sound? `FEEDBACK_HOLD_MS` in `app/services/threat_check_rules.py` is the one constant
(regenerate `frontend/src/generated/threatCheck.ts` with `scripts/gen_threat_check_ts.py`).
