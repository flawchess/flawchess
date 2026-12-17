---
id: SEED-261216-s5b
status: closed
planted: 2026-12-16
planted_during: Phase 282 (Threat Check as a Train mode), final review round
trigger_when: after Phase 282 is released; small, all of it is live on prod already
scope: app/services/blunder_check_service.py, app/repositories/train_repository.py (upsert_settings, tick), frontend Blunder Check host; no schema change expected
---

# SEED-261216-s5b: Streak days lost or doubled outside Threat Check

Promoted 2026-12-16 into Phase 282 (`.planning/phases/282-threat-check-train-mode/`, D-42 to D-44, AC-22), and
implemented there. The open decision of item 2 went with the recommendation. Prod check: `UAT.md` Q-83.

Found by the Phase 282 reviewers in code that phase did not change. All three are on prod.

1. **Blunder Check: a session played to its end is only completed by the Next on its last solution.**
   Close the app there and the day is lost: the next Start expires the session, the streak reads a
   missed day and spends a freeze. Traced, not reproduced. It weighs more since one finished mode is the
   whole day (282 D-30). Threat Check had the same defect and the fix to copy: `_complete_if_over` in
   `threat_check_service.py` completes the session with its last answer, and the host reopens the last
   solution from its marker (282 D-40).
2. **Widening the schedule judges past days that were not scheduled then.** Ticking a weekday again
   makes `tick_days` read earlier unscheduled days as missed, and the streak can fall to 0 with no
   freezes left (reproduced). The twin effect credits training on an off day twice.
   Open decision: settle up to yesterday under the old mask before the new one is stored, or keep a
   "schedule valid from" date. Recommendation: the first, it needs no column.
3. **Blunder Check: size 0 and back opens a second session on the same day** (282 UAT Q-59). Threat
   Check reopens the day's session in the settings save (`_reopen_switched_off`).

After a fix, check whether any prod streak can be restored from the stored sessions; the days are
still in `blunder_check_sessions` (`expired`, every window with an outcome).
