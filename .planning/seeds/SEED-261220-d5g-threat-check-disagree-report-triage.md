---
id: SEED-261220-d5g
status: dormant
planted: 2026-12-20
planted_during: first read of the Disagree reports in prod, three days after the Threat Check launch (12 reports on 12 questions, 11 of them the owner's, all on keys of rules version 5)
trigger_when: Once more Disagree reports have come in (owner, 2026-12-20: twelve reports, eleven of them his own, are too few to settle candidates 2 to 4). Then triage the new reports, re-read the candidates against them, and take them as one rule round. Candidate 1 is done, candidate 2 is covered by Phase 285 (rules version 8)
scope: Grader rules only (`threat_grader.py`, `threat_material.py`, `threat_check_rules.py`), each change a `GraderRules` switch measured with `scripts/threat_check/measure_rules.py`, a rules version bump and a pool refill. One copy change on the solution screen (report 11)
---

# SEED-261220-d5g: what the Disagree reports say about the rules

**Status 2026-12-20:** candidate 1 (the pin bug) is fixed, rules version 7. Candidates 2 to 4 are
open. The owner's call: collect more Disagree reports first. `scripts/threat_check/triage_reports.py
--db prod` regrades every reported position under the current rules and writes the open ones as a
label sheet.

**Status 2026-12-24:** SEED-261220-s7t is closed (Phase 285, rules version 8, released in #571). Its rule D2
no longer asks a threat question whose key is engine-only, which covers candidate 2. Candidates 3 and 4 and the
copy of report 11 are open, plus what s7t left behind, see "Taken Over From SEED-261220-s7t".

**Status 2026-12-25:** rule round 9 (rules version 9) narrows that rule on the owner's word: "If it's hard to
find but clearly forced, I want to keep it in." An engine-only key is asked again when every good defence
loses at least 2 points of material or gets mated (`FORCED_LOSS_MIN_MATERIAL` in `threat_check_rules.py`,
with the measurement). Reports 12 to 14 stay out. The Maia cut stays as it is (owner).

**Status 2026-12-30:** nine more reports (15 to 24) are in. Every report now has a row, a status and an
"ignored on purpose" mark in `reports/threat-check/disagree-reports.md`, which also holds the analyses of
15 to 24. Candidate 3 is item C there (reports 10 and 17), candidate 4 is item B, now wider (reports 5
and 22). New: items A (parry copy), D (a trade counted as a win) and E (near-ties in the delay rule).
Rule round 10 (rules version 10) settles candidates 3 and 4 and items A to C. D is left alone on purpose. Open: E and the triage
script (F).

## Why This Matters

The Disagree button exists to feed rule fixes. The first twelve reports are read here position by
position, each searched with Stockfish at 20M nodes. Six of the owner's eleven reports are
justified. They point at one bug and at three rule candidates, two of which shrink the class that
SEED-261220-s7t measures from the answer side (subtle threats nobody draws: 14% passed).

## Relation to SEED-261220-s7t

s7t proposes to stop asking for a whole class (no paying capture, no mate, a pawn at most) and
leaves open whether the class should be narrower. This seed answers that for the reported
positions: some of those keys are plain wrong (reports 10, 12, 13, 14), others are right and only
hard (1, 2, 3, 4, 11). Candidates 2 and 3 below separate the two by a rule instead of regrading
the whole class as unclear. Reports 5 and 8 are outside s7t's class (paying captures).

## Method

- Positions rebuilt from `threat_check_windows` (`start_fen`, `move_ucis`) and the stored key
  (`threat_check_questions.lines`).
- Stockfish, 20M nodes, 8 threads: the question position (MultiPV 3) and the position after the
  pass (MultiPV 6), plus single lines where a claim needed one.
- "Cost" is the grader's own number: the player's expected score with their best move minus their
  expected score after the pass and the opponent's move. "Stored" is the 400k-node value in the
  key, "deep" the 20M-node value.
- Scripts and raw output: `temp/threat-check/disagree-triage/` (gitignored; `deep.py` and
  `deep2.py` for the searches, `size.py` to `size3.py` for the sizing on the recordings).

## The positions

Links open the FlawChess analysis board from the trainer's side. "After the pass" is the position
the grader judges: the opponent to move.

### Report 1: window 356, question 1. Key f5. Key is right

White to move, ES 0.36. Game: Rg1.
[before the pass](https://flawchess.com/analysis?fen=1k5r%2F1pp1p3%2Fp2p1p2%2F3P4%2F4P1Q1%2F3q3p%2FP3N3%2F2R4K%20w%20-%20-%202%2036&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=1k5r%2F1pp1p3%2Fp2p1p2%2F3P4%2F4P1Q1%2F3q3p%2FP3N3%2F2R4K%20b%20-%20-%203%2036&orientation=white)

- Report: not a threat, "I don't think f5 wins material here". Answered "No threat".
- Stored: forced material 1, cost 0.21. Deep: cost 0.25 (-1.5 to -5.7).
- f5 hits the queen, the only guard of e4 and e2. exf5 Qxd5+ Kh2 Rg8 wins the queen for a rook;
  Qg3 Qxe4+ and Qxf5 Qxe2 lose the knight.
- The key shows "material 1" (what the four-ply search counts), which undersells it. No rule
  change.

### Report 2: window 397, question 3. Key Nxd3. Key is right, and worth nothing

White to move, ES 0.38. Game: Rhe3.
[before the pass](https://flawchess.com/analysis?fen=r5k1%2Fpp3r1p%2F3q2pQ%2F3pnp2%2F8%2F2PB3R%2FPP4PP%2F4R1K1%20w%20-%20-%200%2020&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r5k1%2Fpp3r1p%2F3q2pQ%2F3pnp2%2F8%2F2PB3R%2FPP4PP%2F4R1K1%20b%20-%20-%201%2020&orientation=white)

- Report: answer should count, "The solution is correct, but very hard to see". Answered "No
  threat".
- Stored: forced material 1, cost 0.003. Deep: cost -0.006.
- Nxd3 Rxd3 Qb6+ Kh1 Qxb2 wins the b-pawn. After it the eval is -1.6, against -1.5 before the
  pass: White was worse anyway and gets h4 with play.
- The engine's own first choice after the pass is Ng4 (cost 0.17, a "near" line), which an arrow
  would have got wrong.
- No rule separates this from pawn wins the owner kept on earlier sheets (see "Tested and
  rejected").

### Report 3: window 602, question 4. Key Nd7, Bc4. Key is right, thin

White to move, ES 0.73. Game: b3.
[before the pass](https://flawchess.com/analysis?fen=r3k2r%2F2p2ppp%2Fp1n1bn2%2F2B1p3%2F4P3%2F6P1%2FPPP1NPBP%2F3R1RK1%20w%20kq%20-%203%2016&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r3k2r%2F2p2ppp%2Fp1n1bn2%2F2B1p3%2F4P3%2F6P1%2FPPP1NPBP%2F3R1RK1%20b%20kq%20-%204%2016&orientation=white)

- Report: not a threat, "Nd7 may not necessarily force a material win". Drew Bxa2 (wrong arrow).
- Stored: Nd7 forced 1, cost 0.06; Bc4 forced 1, cost 0.02; Bxa2 refuted by the veto (-0.08).
  Deep: Nd7 0.055, Bc4 0.010.
- The pawn is won: Nd7 Be3 Nb4 Rd2 Nxa2 b3 Nb4 and the knight gets out, White stays +2.1.
  The owner's Bxa2 loses the bishop to b3 (+4.3 after Nd7 Be3 Bxa2 b3).
- The material search's own line for Nd7 and Bc4 ends in that refuted Bxa2. The win holds only
  because the knight can take instead. Worth a look in the next round: a win whose search line
  runs through a vetoed capture.

### Report 4: window 376, question 2. Key Bf6. Key is right

White to move, ES 0.52. Game: dxe6.
[before the pass](https://flawchess.com/analysis?fen=r2q1rk1%2F1b1p1ppp%2Fp3p3%2F2pP2b1%2F8%2F1PN2N2%2FP1P2PPP%2FR2QR1K1%20w%20-%20-%200%2014&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r2q1rk1%2F1b1p1ppp%2Fp3p3%2F2pP2b1%2F8%2F1PN2N2%2FP1P2PPP%2FR2QR1K1%20b%20-%20-%201%2014&orientation=white)

- Report: not a threat, "Pretty sure Bf6 is not a threat here, it just saves the bishop from
  being captured". Answered "No threat".
- Stored: forced material 1, cost 0.16. Deep: 0.17 (+0.1 to -1.8).
- The bishop was not hanging: the queen guards it, Nxg5 Qxg5 is a trade, so the parry test
  rightly sees no parry. Bf6 attacks c3 with the rook on a1 behind it and wins d5 (Qd2 Bxd5,
  Nxd5 Bxa1).

### Report 5: window 21, question 2. Key Qxg6+. The owner is right

Black to move, ES 0.74. Game: Rb1+.
[before the pass](https://flawchess.com/analysis?fen=1q6%2F2p2Q2%2Fp1pk2p1%2F3p4%2F3R4%2F5P2%2FPrP2P1P%2F2K5%20b%20-%20-%200%2028&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=1q6%2F2p2Q2%2Fp1pk2p1%2F3p4%2F3R4%2F5P2%2FPrP2P1P%2F2K5%20w%20-%20-%201%2029&orientation=black)

- Report: answer should count, "Qf6+ is just as strong as Qxg6+". Drew Qf6+ (wrong arrow).
- Stored: Qxg6+ a paying capture (1), cost 0.26; Qf6+ forced 1, cost 0.26, flagged a delay.
  Deep: Qf6+ 0.325, Qxg6+ 0.311, and four more moves at 0.30.
- Black had one winning move (Rb1+, +3.8; everything else 0.00). Passing costs that, so every
  sensible White move costs 0.30. The engine test rightly finds nothing standing out.
- Qf6+ forces a pawn as fast as Qxg6+ by the search's own profile (1, 1, 1, 1). It leaves the key
  through the delay-of-a-delay chain (D-73): Rxd5+ is a delay of Qxg6+, and Qf6+ takes what
  Rxd5+ takes, later. This reading of the chain is the author's, from the profiles, not traced
  in the code.

### Report 7: window 491, question 1. Key Be6+, Nxf5. Not justified (another trainer)

Black to move, ES 0.63. Game: Ne7.
[before the pass](https://flawchess.com/analysis?fen=2k2r1r%2Fpbq3b1%2F2n4p%2F2pBpp2%2F3p4%2F5NNP%2FPPP2PP1%2FR2Q1RK1%20b%20-%20-%201%2021&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=2k2r1r%2Fpbq3b1%2F2n4p%2F2pBpp2%2F3p4%2F5NNP%2FPPP2PP1%2FR2Q1RK1%20w%20-%20-%202%2022&orientation=black)

- Report: answer should count, no comment. Drew Bxc6 (wrong arrow).
- Bxc6 threatens nothing. Be6+ Kb8 Bxf5 wins a pawn, cost 0.18 stored, 0.24 deep.
- Nxf5 is in the key at a cost of -0.04 stored, -0.05 deep: it loses to Qd7 (both d5 and f5
  attacked), just inside the veto bar of -0.06. A blemish of the bar's noise, not of this report.

### Report 8: window 1217, question 2. Key Bxe5. The owner is right, grader bug (fixed)

White to move, ES 0.58. Game: Ne2.
[before the pass](https://flawchess.com/analysis?fen=r1bqk2r%2F1p1n2p1%2Fp2bp2p%2F1B1pNp2%2FQ2P4%2F2N1P3%2FPP3PPP%2FR4RK1%20w%20kq%20-%204%2013&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r1bqk2r%2F1p1n2p1%2Fp2bp2p%2F1B1pNp2%2FQ2P4%2F2N1P3%2FPP3PPP%2FR4RK1%20b%20kq%20-%205%2013&orientation=white)

- Report: not a threat, "Isn't Bxc5 just a trade? The knight is pinned to the king and can't take
  the pawn on e5" (Bxe5 is meant). Answered "No threat".
- Stored: a paying capture of 1, nothing forced, cost 0.09. Deep: 0.05.
- The static exchange counted Bxe5 dxe5 Nxe5: bishop for knight, then a pawn. The knight on d7
  is pinned to the king by the bishop on b5, so Nxe5 is illegal and Bxe5 is a trade. Candidate 1.

### Report 10: window 364, question 4. Key Ng5. The owner is right

Black to move, ES 0.53. Game: Rd7.
[before the pass](https://flawchess.com/analysis?fen=r2r4%2Fpbq3kp%2F1p4p1%2F2p2p2%2F2P5%2F1P1pPN1Q%2FP4PPP%2F2RR2K1%20b%20-%20-%201%2023&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=r2r4%2Fpbq3kp%2F1p4p1%2F2p2p2%2F2P5%2F1P1pPN1Q%2FP4PPP%2F2RR2K1%20w%20-%20-%202%2024&orientation=black)

- Report: not a threat, "Ng5 seems to win a pawn on h7, but white's best line is not to take it".
  Answered "No threat".
- Stored: forced material 1, cost 0.10. Deep: 0.06.
- Ng5 Qc6 holds the pawn by a mate threat on g2: Qxh7+ Kf6 is 0.00, and the engine plays Qg3 h6
  instead. Every other reply loses h7 and more (-2.8), so Ng5 has exactly one answer, but the
  material is not forced. The four-ply search cannot see it. Candidate 3.

### Report 11: window 371, question 2. Key Qa1. Key is right, the solution copy confuses

Black to move, ES 0.50. Game: h5.
[before the pass](https://flawchess.com/analysis?fen=1r5k%2FbB4p1%2FP4p1p%2F5P2%2FQ1pq4%2F2p2PP1%2F2R3KP%2F8%20b%20-%20-%203%2041&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=1r5k%2FbB4p1%2FP4p1p%2F5P2%2FQ1pq4%2F2p2PP1%2F2R3KP%2F8%20w%20-%20-%204%2042&orientation=black)

- Report: answer should count, "Unclear how h5 prevents a material loss". Answered "No threat".
- Stored: forced material 1, cost 0.10. Deep: 0.12 (0.00 to -1.3), every other White move 0.00.
- Qa1 wins c3: attacked by rook and queen, guarded by the queen alone (Qa1 Re8 Qxc3).
- h5 does not prevent it. Black's three best moves (Qg1+, Qd1, h5) all hold 0.00 by counterplay
  against the king. The solution shows a best move that does not parry the threat and says
  nothing about why. A copy question, not a grader one.

### Report 12: window 432, question 5. Key Ke4, Rf8+. The owner is right

White to move, ES 0.74. Game: a3.
[before the pass](https://flawchess.com/analysis?fen=7r%2F8%2F8%2FR6p%2F7P%2F3k4%2FP4K2%2F8%20w%20-%20-%203%2048&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=7r%2F8%2F8%2FR6p%2F7P%2F3k4%2FP4K2%2F8%20b%20-%20-%204%2048&orientation=white)

- Report: not a threat, "I don't see how Ke4 wins material". Answered "No threat".
- Stored: engine test only, cost 0.21 and 0.23. Deep: 0.19 and 0.21; Black's other moves cost
  -0.05 to -0.07.
- a4 was the only winning move (+3.2; a3 +0.9, Kg3 +0.5). Ke4 and Rf8+ take nothing: they
  activate king and rook, and the lost tempo makes it a draw. Candidate 2.

### Report 13: window 1386, question 3. Key a4, c4+. The owner is right

White to move, ES 0.72. Game: h4.
[before the pass](https://flawchess.com/analysis?fen=8%2F7p%2F6p1%2Fpppk4%2F3p1PP1%2F1P1K4%2F1B5P%2F8%20w%20-%20-%201%2038&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=8%2F7p%2F6p1%2Fpppk4%2F3p1PP1%2F1P1K4%2F1B5P%2F8%20b%20-%20-%202%2038&orientation=white)

- Report: not a threat, "I don't see the material win". Answered "No threat".
- Stored: engine test only, cost 0.21 and 0.24. Deep: 0.26 and 0.29.
- f5 was the only winning move (+3.9, everything else +0.2). The two pawn breaks equalise
  (c4+ bxc4+ bxc4+ Kc2 Ke4) and win nothing. The engine's lines do show Black a pawn or two
  ahead at the end, because White gives the f-pawn or the bishop on the way: candidate 2 as
  written does not catch this one.

### Report 14: window 605, question 4. Key Rc1, Ba3. The owner is right

Black to move, ES 0.74. Game: Rc2.
[before the pass](https://flawchess.com/analysis?fen=2r3k1%2F5pbp%2Fb2p2p1%2Fp2Pp3%2F4P3%2F1P3PPP%2FPB2NK2%2F4R3%20b%20-%20-%201%2026&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=2r3k1%2F5pbp%2Fb2p2p1%2Fp2Pp3%2F4P3%2F1P3PPP%2FPB2NK2%2F4R3%20w%20-%20-%202%2027&orientation=black)

- Report: not a threat, "Rc1 doesn't win anything". Answered "No threat".
- Stored: engine test only, cost 0.39 and 0.25. Deep: 0.43 and 0.27; Nc3 costs 0.26 too.
- Rc2 was the only winning move (+3.2; next best -0.1). Rc1 contests the file and stops it. After
  Rc1 Rxc1 Bxc1 Black is worse (-1.9), so the pass does cost something, but nothing is taken.
  Candidate 2.

## Patterns

1. **The player's own only move (5, 12, 13, 14).** In all four the player had exactly one
   winning move, +3.2 to +3.9, with everything else about equal. Passing costs that move, so the
   engine test reads the opponent's best neutralising moves as threats. The comparison with the
   fourth line does not help when the opponent has two or three sensible moves, as in an endgame.
   The +4.5 cap of rules version 6 makes this more frequent: on the recordings 8.5% of the threat
   keys above ES 0.7 are engine-only, about 4% below.
2. **The rules text.** `trainRules.ts` says a threat is to "win material or give mate". An
   engine-only key does neither. The owner's comments apply that definition every time ("I don't
   see the material win", "doesn't win anything").
3. **Pins in the static count (8).** Already worked around once (D-73, `_is_trade` asks for a
   legal recapture because "the static count knows no pins").
4. **The search's horizon (10).** A win counted over four plies that one precise reply holds.
5. **Right and hard (1, 2, 3, 4, 11).** Five of eleven. Two of them (2, 3) cost next to nothing.

## Answer data, prod, 2026-12-17 to 2026-12-20

All trainers, by what the key of a threat question holds:

| Key | Questions | Answers | Caught | "No threat" |
|---|---|---|---|---|
| A mate | 218 | 21 | 14 (67%) | 4 |
| A paying capture | 2,996 | 485 | 392 (81%) | 63 |
| Search-only win, engine cost 0.15 or more | 779 | 100 | 35 (35%) | 50 |
| Search-only win, engine cost under 0.15 | 283 | 48 | 5 (10%) | 35 |
| Engine-only | 325 | 39 | 6 (15%) | 33 |
| Search-only and engine-only together | 35 | 4 | 0 | 4 |

## Rule candidates

Sizes are from the 2,001 recorded questions in the eligibility band (1,051 threats), graded with
the registry and post-processed (`temp/threat-check/disagree-triage/size3.py`). Only candidate 1
is implemented in the grader.

### 1. Pins in the capture count (done, rules version 7)

`GraderRules.exchange_pins`: the count that prices a capture leaves out a piece pinned to its own
king, unless the capture keeps it on the pin line. Fixes report 8. It works in both directions: a
capture is no threat when only a pinned piece "wins the pawn back", and it is one when only a
pinned piece "guards" the target. The parry test's own count (`capture_targets`) stays blind to
pins, as D-65 wants it.

- Size (`measure_rules.py`, "before round 7"): 7 of 2,001 recorded keys change, 7 moves join and
  1 leaves; threat / unclear / none goes from 1051 / 172 / 778 to 1053 / 170 / 778. Agreement with
  the owner's earlier labels is unchanged (17 of 24, 6 of 7, 28 of 43).
- The seven, read by the author: `anchor-93275-16-lead2` loses cxd4 (the same trade as report 8,
  a knight pinned on c6). Five gain a capture of a pawn that only a pinned pawn guards (`seed-213`
  Nxe4, `anchor-266960-50` Nxf3+, `anchor-2260610-29-lead1` fxe5, `anchor-2235301-66` lead 1 and
  lead 2 Rxa4). `seed-654` gains exd5 and is the arguable one: the count is right (the knight on
  c3 is pinned), but the engine holds the pawn with a queen trade first (Qe5+). It is the fixture
  entry whose expectation changed. Owner spot-check open.
- The sheet for labels: `temp/threat-check/round7/sheet.md` (gitignored; regenerate with
  `measure_rules.py --sheet "before round 7"`).
- With the real engine the reported position now grades "none".
- `anchor-971216-16` (round 4, Qxe4+): the legal-recapture test in `_is_trade` was a workaround
  for the same blindness. It stays as the net below the count.

### 2. An engine-only threat needs something concrete (reports 12, 14; not 13)

A move in the key by the engine test alone stays a threat only when the engine's line holds a mate
or ends with the opponent ahead in material; otherwise the question is unclear ("No threat" and
the arrow both score one point).

- Size: 42 questions hold such a move, 31 keys become unclear (3% of the threat keys).
- Earlier labels: every question the owner labelled a threat with an engine-only key on the
  first sheet keeps a key (Re7, Rxg3+, Qe5, Re6 twice, g2), and so does Rc8 on R5.19. Be4+ would
  leave the key it shares with Re7. The one "none" label (Ne4, `anchor-820226-25`) is not fixed.
- Weakness: material read off an engine line can be the defender's sacrifice (D-54). As an added
  condition it only removes keys, but it lets report 13 through.
- Open: what "ahead at the end" means for a line that stops inside an exchange. The sizing asked
  for one pawn or more on each of the last two plies.

### 3. A search-only win must show in the engine's line (report 10)

A win found by the material search alone (no paying capture, no mate) that costs less than the
plain bar (0.15) leaves the key when the engine's own line for the move never takes the material.

- Size: 25 questions, 20 keys become empty (unclear or none).
- Earlier labels: agrees with "unclear" on `seed-159` (Bxd5). Wrongly drops b7 in the won pawn
  ending `anchor-404989-117`, where the recorded line holds no promotion in twelve plies: needs an
  exemption for decided positions or a look at that recording.
- Keeps reports 2, 3 and 11, where the engine's line does take the pawn.

### 4. Delay of a delay (report 5)

A move that forces as much as soon as the key move by the search's profile, and that the engine
rates no lower, should not leave the key as a delay of a delay. One case, and the chain is the
author's reading: trace it in `_redundant_next_to_a_win_that_stays` before writing a rule, and
check `anchor-2230789-37-lead2`, the case D-73 was made for.

## Tested and rejected

- **A flat cost bar for search-only wins** (in the key only from 0.15). It would take out reports
  2, 3, 10 and 11. On the earlier sheets it is right four times and wrong four times: the owner
  kept Bd5 at 0.04 (`seed-1432`), d5 at 0.08 (`seed-1295`), Nxe3 at 0.13 (R5.15) and b7 at 0.00,
  and dropped or called unclear exf4 at -0.02, Rd1 at 0.12 (R5.17), Nxc3 at 0.15 and Bxd5 at 0.00.
- **Measuring the cost from the player's second-best move** (so that a lost only move does not
  count). It cannot tell "the player had a shot" from "the player has one parry": in both the
  second-best move scores what the pass does. On six positions the owner labelled engine-only
  threats, two have a gap between best and second-best as large as reports 12 to 14 (0.24, 0.21).
- **Dropping the engine test altogether.** Six of seven engine-only keys on the first sheet are
  labelled threats.

## Taken Over From SEED-261220-s7t (closed 2026-12-24)

Read these together with the next rule round. The data and tables are in the closed seed.

- **One-pawn wins.** They stay asked and are the weakest question type: caught 19% after the Maia cut (74
  answers), not rising with the level. Re-read them at about 200 answers, with the stored Maia probability and
  the engine cost: does the part with a cost of 0.30 or more (35% on 17 answers) hold up as teachable, and
  should the rest be excluded? Candidate 3 bears on the same keys.
- **The Maia cut value (15%).** No new answers arrive below it. The 15 to 30% bucket (27% caught on 49 answers)
  is the one to watch.
- **"No threat" questions** have no difficulty measure. Not looked at.

## Open questions

- Report 13: is a pawn break that equalises a threat? If not, candidate 2 needs a second
  condition (for example that the opponent is not worse than equal after it).
- Reports 2 and 3: right by the rules, worth nothing by the engine. s7t's option 1 (unclear for
  the whole class) would cover them; candidates 2 and 3 do not.
- Report 11: should the solution say when the best move offsets a threat instead of parrying it?
- Rule changes retire every unserved window (D-12). Candidates 2 to 4 should ship as one round.
