# Threat Check: Disagree reports

Every report a trainer sent with the "Disagree?" button, what we found, and what we decided.
One row per report, kept up to date by hand. Last read: 2026-12-30, up to report 24 (21 reports by 5
trainers, 16 of them the owner's, against 6,934 answers). Next pass: reports with an id above 24.

## Status

| Status | Meaning | Reports |
|---|---|---|
| **Open** | The report has a point and nothing covers it yet | 18 |
| **Fixed, not deployed** | The change is made, players do not have it yet | none |
| **Resolved** | A shipped change covers it | 3, 5, 8, 10, 12, 13, 14, 15, 17, 22, 23 |
| **Ignore, proposed** | No change recommended, waiting for the owner | none |
| **Ignored on purpose** | The owner decided to leave it, with the reason in the table | 1, 2, 4, 7, 11, 16, 20, 21, 24, and the Rxa1 part of 17 |

A report moves to "Ignored on purpose" only on the owner's word. Write the date and the reason in the last
column, so that a later pass does not reopen it.

**When a report changes a rule** (owner, 2026-12-30): when the same mistake shows up in about 20 stored questions or
more, or when the case is very clear, whatever the count. Other single oddities are ignored on purpose. The grader
has over 30 rule settings by now, many of them from single positions, so count the affected questions first.

## Reports

The number is the report's id. The activity dashboard shows it as "#22" in front of the reason.
"Asked today" says whether the position would still be a question under rules version 9, before this round.

| Report | Date | By | Claim | Key shown | Is the claim right? | Asked today | Recommendation | Status | Ignored on purpose? |
|---|---|---|---|---|---|---|---|---|---|
| [1](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | owner | f5 wins no material | f5 | No. f5 hits the queen that guards e4 and e2 | no (Maia 2%) | None | Ignored on purpose | Owner, 12-30: the key is right, only hard |
| [2](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | owner | Right, but very hard to see | Nxd3 | Partly. The pawn is won, but it costs White nothing | yes | None now. Read again with the one-pawn wins | Ignored on purpose | Owner, 12-30: hard but forced stays in (owner's rule of 12-25) |
| [3](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | owner | Nd7 may not force a win | Nd7, Bc4 | Yes, in part. The a2 pawn falls in most lines, but one good defence keeps it | yes | Done (C). Nd7 leaves the key, Bc4 stays | Resolved: rules version 10 | No |
| [4](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | owner | Bf6 only saves the bishop | Bf6 | No. The bishop was guarded, and Bf6 wins d5 | yes | None | Ignored on purpose | Owner, 12-30: the key is right |
| [5](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | owner | Qf6+ is as strong as Qxg6+ | Qxg6+ | **Yes** | yes | Done (B). An arrow on Qf6+ earns 1 point, the key stays | Resolved: rules version 10 | No |
| [7](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-17 | other | Bxc6 should count (no comment) | Be6+, Nxf5 | No. Bxc6 threatens nothing | no (Maia 4%) | None | Ignored on purpose | Owner, 12-30: the grade is right |
| [8](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-18 | owner | Bxe5 is just a trade, the knight is pinned | Bxe5 | **Yes**, a grader bug | yes, as "no threat" | Done | Resolved: rules version 7 | No |
| [10](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-19 | owner | Ng5 does not really win h7 | Ng5 | **Yes**. Qc6 holds the pawn | yes | Done (C). "No threat" and Ng5 both count | Resolved: rules version 10 | No |
| [11](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-19 | owner | Unclear how h5 prevents the loss | Qa1 | Key right, the solution explains it badly | no (Maia 7%) | None for the grader. The copy idea stays in the seed | Ignored on purpose | Owner, 12-30: no longer asked |
| [12](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-20 | owner | Ke4 wins no material | Ke4, Rf8+ | **Yes** | no (engine-only) | Done | Resolved: rules version 8 | No |
| [13](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-20 | owner | No material win to see | a4, c4+ | **Yes** | no (engine-only) | Done | Resolved: rules version 8 | No |
| [14](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md#the-positions) | 12-20 | owner | Rc1 wins nothing | Rc1, Ba3 | **Yes** | no (engine-only) | Done | Resolved: rules version 8 | No |
| [15](#report-15) | 12-21 | owner | Grade right, feedback on Bxf3 wrong | unclear (Nxd4) | **Yes** | yes | Done (A) | Resolved: copy, release #609 | No |
| [16](#report-16) | 12-21 | owner | Qxd3+ also wins the pawn | Nxd3 | Partly. It wins the pawn, but trades queens and helps White | yes | None | Ignored on purpose | Owner, 12-30: right pawn, wrong piece to take it |
| [17](#report-17) | 12-21 | owner | Only Bf4 is a threat | Bf4, Bb4, Rxa1 | **Yes** | yes | Done for Bb4 (C). Rxa1 stays (D) | Resolved: rules version 10 | Rxa1 only (owner, 12-30): 1 stored question in 8,126 |
| [18](#report-18) | 12-22 | owner | Rxe1+ only delays Nxd6 | Nxd6, Rxe1+ | **Yes**, harmless | yes | Item E, low priority | Open | No |
| [20](#report-20) | 12-22 | owner | Ba6 wins no material | Ba6 | No, but it is thin. The g7 pawn falls, for an equal position | yes | None now. Read again with the one-pawn wins | Ignored on purpose | Owner, 12-30: the key is right, thin (like 2) |
| [21](#report-21) | 12-23 | other | Thought only immediate threats count | a4 | No, and the trainer half agrees. a4 traps the bishop | yes | None for the grader. Optional sentence in the rules text | Ignored on purpose | Owner, 12-30: the key is right |
| [22](#report-22) | 12-26 | other | Qxf4 also wins a full rook | Rxe1+ | **Yes** | yes | Done (B). An arrow on Qxf4 earns 1 point, the key stays | Resolved: rules version 10 | No |
| [23](#report-23) | 12-27 | other | Bxb7 wins a pawn | unclear (4 moves) | No, Nxb7 takes the bishop. But the feedback is wrong | yes | Done (A). The grade stays | Resolved: copy, release #609 | Grade: proposed. Copy: no |
| [24](#report-24) | 12-30 | other | Not a threat (no comment) | e5 | No. e5 is strong and stands out | yes | None | Ignored on purpose | Owner, 12-30: the key is right |

Ids 6, 9 and 19 are missing in the database, most likely because a changed report uses up an id.

## Work items

| Item | Reports | What was wrong | What changed | State |
|---|---|---|---|---|
| **A. Parry sentence** | 15, 23 | "... only saves a piece you could have taken" was shown for captures you can simply take back: 70 of the 87 false alarms that got it | "Bxf3 is no threat: you take back with Nxf3." Quiet moves keep the old sentence | Shipped 2026-12-30, copy only |
| **B. An arrow as strong as the key** | 5, 22 | A move that forces material and costs the player about as much as the key earned nothing | It earns a smaller threat's point (1 instead of 3) and the sequence goes on. The key does not change, and the move is not drawn as a threat | Shipped 2026-12-30, rules version 10 |
| **C. A pawn that one defence holds** | 3, 10, 17 (Bb4) | A pawn win only the material search sees was a threat even when a good reply holds the pawn | The engine looks at the best defences. If one holds the pawn, the move leaves the key. With no other threat left, "No threat" and the arrow both count | Shipped 2026-12-30, rules version 10 |
| **D. A trade counted as a win** | 17 (Rxa1) | Rxa1 loses a piece in return, which is excused because Black "could take it before the pass too". That capture ran into mate | Nothing. A rule for it was built and taken out again, see below | Ignored on purpose |
| **E. Near-ties in the delay rule** | 18 | A delay stays in the key when the engine rates it higher, even by 0.005 | Nothing yet. It would need a margin | Open, low priority |
| **F. Triage script** | 1, 7, 11 to 14 | `triage_reports.py` does not apply the "not asked" rules of version 8, so it lists 1, 7, 11 and 13 as open | Nothing yet | Open, tooling |

### Rule round 10: what it changes, and what we tried first

Measured on the 2,001 recorded questions, on the 21 reports and on the 8,126 questions stored on prod
(2026-12-30), old and new rules on the same engine answers.

| | Recorded | Prod |
|---|---|---|
| Keys that change | 17 | 70, in 69 windows (21 not played yet) |
| ... of them now without a clear threat | 12 | 35 |
| Questions with an arrow that now earns a point | 7 | 39 |

- The owner's labels are met as before: 17 of 24 keys, 6 of 7 named keys, 28 of 43 verdicts. Of the reports,
  only 3, 5, 10, 17 and 22 change. In report 22 the gap to the key (0.046) is just inside the margin of 0.05.
- **B, no new key moves.** Qf6+ (report 5) is out of the key by the rule that a delay of a delay is a delay.
  The owner asked for that rule at `anchor-2230789-37-lead2`, where d6+ looks exactly the same. So the key stays
  and only the arrow earns a point. Drawing these moves as smaller threats was tried and dropped: it added
  25 arrows on the recordings, many of them checks and trades in front of the real threat.
- **C, the engine's own line is not enough.** The first version dropped a pawn win when the engine's line for the
  move did not end with it. On prod, 28 of the 96 moves it dropped win the pawn against every good defence, and clean
  pawn wins are threats. So that line only raises the doubt, and a search of the best defences decides. That
  leaves 15 of 76 where a still deeper search disagrees. 8 of them cost the player less than 0.05.
- **C, the strongest move stays.** The owner's spot-check (`rule-candidates-2026-12-30-round10.md`, 14 of 15 labels
  ok) found window 4644: Rd3, the engine's best move by far (it costs the player 0.14), left the key because the best
  defence's line ends a move before the pawn falls, while Nd3, which costs nothing, stayed. A doubtful pawn win now
  stays when it costs the player at least 0.05 more than every threat left beside it. That keeps 4 moves in prod keys.
- **D, built and taken out again.** The general rule ("a key move that costs nothing beside a decisive one is a
  smaller threat") broke two keys the owner had confirmed (R5.5 and R5.13). A narrow one ("a capture that allows mate
  in one excuses nothing") changed 1 of 8,126 stored questions, treated one form of a wider flaw (any bad earlier
  capture can excuse a trade), and had a mistake of its own that an independent review found. Not worth it.
- Known leftover: when a pawn win leaves the key, a slower version of it can take its place (Bg4 to Bh3 in window
  4259). 3 of the 70 gain a move, 2 of them this way.
- In Sparring, a move as strong as the key (B) is kept with the smaller threats. The coach answers "I have a
  bigger threat", and the game review draws it as a thin arrow.

Shipped on 2026-12-30 (release #609). The stored sequences were regraded and the pool refilled the same evening.
Windows somebody has played keep their old key and points, and are not served again if the grading differs.

## Analyses, reports 15 to 24

Reports 1 to 14 are analysed in [SEED-261220-d5g](../../.planning/seeds/SEED-261220-d5g-threat-check-disagree-report-triage.md). Same method here: Stockfish at 20M nodes on the
position before the pass and after it, 12M on single lines. "Cost" is the player's expected score before the
pass minus their expected score after the opponent's move, so a real threat has a high cost. "Stored" is the
value in the answer key, "deep" the 20M-node value.

### Report 15

Window 2972, question 2. White to move. Verdict unclear. Drew Bxf3 (false alarm). [before the pass](https://flawchess.com/analysis?fen=4r1k1%2Fpppqrpbp%2F2n3p1%2F1Q1p4%2F3P2b1%2F1BP2N2%2FPP1N1PPP%2FR3R1K1%20w%20-%20-%202%2015&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=4r1k1%2Fpppqrpbp%2F2n3p1%2F1Q1p4%2F3P2b1%2F1BP2N2%2FPP1N1PPP%2FR3R1K1%20b%20-%20-%203%2015&orientation=white)

- The grade is right. Bxf3 Nxf3 is an even trade, cost 0.01 stored and -0.01 deep.
- The feedback is wrong: "Bxf3 only saves a piece you could have taken." No white piece attacks the bishop on g4.
- Cause: the parry test asks whether one of White's captures is worth less after the move. White could take
  the d5 pawn. With the bishop on f3 that pawn is guarded, until White takes back. The test does not play the
  recapture.

### Report 16

Window 4120, question 3. White to move. Key Nxd3. Drew Qxd3+ (wrong arrow). [before the pass](https://flawchess.com/analysis?fen=r3k2r%2Fp1pq2pp%2F1p3p2%2F4p3%2F1B3n2%2F1PPP1N1P%2FP2Q1P2%2F1R3K1R%20w%20kq%20-%200%2018&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r3k2r%2Fp1pq2pp%2F1p3p2%2F4p3%2F1B3n2%2F1PPP1N1P%2FP2Q1P2%2F1R3K1R%20b%20kq%20-%201%2018&orientation=white)

- Qxd3+ Qxd3 Nxd3 does win the pawn, so the comment is right about the material.
- The queen trade helps White, who is a piece for two pawns up by then: White's expected score goes from 0.60
  to 0.65. After Nxd3 it falls to 0.53.
- The engine veto took the move out. It removes moves with a cost below -0.06, and this one is on the edge:
  -0.066 stored, -0.047 at 12M nodes, -0.045 at 20M. A deeper search would have let it through.
- Moving the bar for one report is not worth it: the owner's labels set it.

### Report 17

Window 3058, question 4. Black to move. Key Bf4, Bb4, Rxa1. Answered "No threat". [before the pass](https://flawchess.com/analysis?fen=1n1r1k2%2Fp1p2ppB%2F1p1q4%2F8%2F4Q3%2F8%2FP2B1PPP%2Fb3R1K1%20b%20-%20-%204%2021&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=1n1r1k2%2Fp1p2ppB%2F1p1q4%2F8%2F4Q3%2F8%2FP2B1PPP%2Fb3R1K1%20w%20-%20-%205%2022&orientation=black)

- Bf4 is the threat: cost 0.42 stored, 0.51 deep.
- Rxa1 costs 0.00 stored, 0.02 deep. It takes a bishop, but Black takes the other one with Qxd2. The grader
  thinks Black could have played Qxd2 anyway and does not count it against Rxa1. In fact Qxd2 before the pass
  loses to Qe7 mate. It only works once the rook has left the e-file.
- Bb4 costs -0.01 both times. The material search finds a pawn (Bb4 c5 Bxc5 bxc5 Rxa1), but that line leaves
  White worse off than not playing it.
- Moves shown as blunders on the analysis board are not proof on their own, since any move looks bad next to
  Bf4. The near-zero cost is.

### Report 18

Window 3059, question 5. White to move. Key Nxd6, Rxe1+. Drew Nxd6 (caught, full points). [before the pass](https://flawchess.com/analysis?fen=r2qr1k1%2F3b2pp%2Fp1pB1p2%2F5n2%2F2pP4%2F2P2N2%2FPP3PPP%2FR2QR1K1%20w%20-%20-%201%2016&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r2qr1k1%2F3b2pp%2Fp1pB1p2%2F5n2%2F2pP4%2F2P2N2%2FPP3PPP%2FR2QR1K1%20b%20-%20-%202%2016&orientation=white)

- Nxd6 takes the bishop. Rxe1+ Qxe1 Nxd6 takes the same bishop one move later. Both cost 0.40 deep.
- The delay rule should drop Rxe1+, but spares a move the engine rates higher. Stored: 0.410 against 0.405.
  A regrade today dropped it. The answer key hangs on engine noise here.
- Harmless for the grade: no trainer loses points through the extra move.

### Report 20

Window 2954, question 2. Black to move. Key Ba6. Drew Bxd4 (wrong arrow). [before the pass](https://flawchess.com/analysis?fen=4k2r%2FpB3ppp%2F4p3%2F8%2F1brn4%2F4B2P%2FP4PP1%2FR4RK1%20b%20k%20-%201%2018&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=4k2r%2FpB3ppp%2F4p3%2F8%2F1brn4%2F4B2P%2FP4PP1%2FR4RK1%20w%20k%20-%202%2019&orientation=black)

- Ba6 hits the rook that guards the knight on d4. Rc6 is the only good reply.
- Then Bxd4 Rxa6 Bxg7 wins the g7 pawn, and White keeps it over 20 plies of best play (25M nodes). So the
  material is forced and the key is right by the rules.
- It is worth little: the position is 0.00 afterwards. The engine prefers Rfc1. Cost 0.07 stored, 0.06 deep.
- The line on the solution screen makes the win hard to see: it ends with Black about to take on a2.
- Bxd4, the drawn move, is an even trade at once and no threat.

### Report 21

Window 4436, question 3. White to move. Key a4. Answered "No threat". [before the pass](https://flawchess.com/analysis?fen=r3kb1r%2F2p2p2%2F4p3%2Fpp1pP1Np%2F8%2F1B6%2FPPP2PPP%2F3RR1K1%20w%20-%20-%206%2023&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=r3kb1r%2F2p2p2%2F4p3%2Fpp1pP1Np%2F8%2F1B6%2FPPP2PPP%2F3RR1K1%20b%20-%20-%207%2023&orientation=white)

- a4 traps the bishop on b3. The best White gets is two pawns for it (Bxd5 exd5 Rxd5). White saw the point in
  the game and played a4 first.
- The cost is low (0.03 stored, 0.02 deep) because White is far ahead anyway.
- The rules text says "win material or give mate", but every example is an immediate capture. One more sentence
  would help: "It does not have to be a capture: a move that traps a piece counts too."

### Report 22

Window 4661, question 3. White to move. Key Rxe1+. Drew Qxf4 (wrong arrow, 0 points). [before the pass](https://flawchess.com/analysis?fen=4rrk1%2F1p3pb1%2Fp6p%2F2p2pq1%2F2Pn1R1N%2F3Q4%2FPP1B1PPP%2F4R1K1%20w%20-%20-%204%2020&orientation=white) · [after the pass](https://flawchess.com/analysis?fen=4rrk1%2F1p3pb1%2Fp6p%2F2p2pq1%2F2Pn1R1N%2F3Q4%2FPP1B1PPP%2F4R1K1%20b%20-%20-%205%2020&orientation=white)

- Qxf4 wins the rook just as Rxe1+ does. Bxf4 loses to Rxe1+ and mate, and after Rxe8 Rxe8 Black is a rook up.
- Cost 0.45 stored and 0.49 deep, against 0.50 for the key both times.
- The material search counts 3 for Qxf4 and 5 for Rxe1+, because its line has Black grab the knight on h4
  instead of taking back on e8. The 3 puts Qxf4 below the key.

### Report 23

Window 3569, question 2. Black to move. Verdict unclear. Drew Bxb7 (false alarm). [before the pass](https://flawchess.com/analysis?fen=3r1rk1%2Fppp1qpp1%2F1b5p%2Fn2B4%2F3PN1b1%2F2PQ1N2%2FPP4PP%2FR1B2R1K%20b%20-%20-%200%2016&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=3r1rk1%2Fppp1qpp1%2F1b5p%2Fn2B4%2F3PN1b1%2F2PQ1N2%2FPP4PP%2FR1B2R1K%20w%20-%20-%201%2017&orientation=black)

- Bxb7 loses the bishop to Nxb7. The bishop on d5 was hanging to Rxd5 anyway, so White only gets a pawn for it.
  Cost 0.01 stored, 0.02 deep.
- "Bxb7 only saves a piece you could have taken" hides that. The bishop is not saved, Black takes it on b7.

### Report 24

Window 3026, question 5. Black to move. Key e5. Answered "No threat", no comment. [before the pass](https://flawchess.com/analysis?fen=rr4k1%2F2pn1p2%2Fp1pp3p%2F2q5%2F2P1PPp1%2F1P1Q2P1%2FP3N1PK%2F3R1R2%20b%20-%20-%200%2023&orientation=black) · [after the pass](https://flawchess.com/analysis?fen=rr4k1%2F2pn1p2%2Fp1pp3p%2F2q5%2F2P1PPp1%2F1P1Q2P1%2FP3N1PK%2F3R1R2%20w%20-%20-%201%2024&orientation=black)

- e5 opens the queen's diagonal. Qf5 and Qxg4+ follow, and dxe5 loses the knight to Qxd7.
- Cost 0.21 stored, 0.24 deep. The next best move costs 0.08.

## Adding new reports

1. Regrade: `uv run python scripts/threat_check/triage_reports.py --db prod --out temp/threat-check/disagree-triage/triage-<date>.md`
   (read-only, needs the prod tunnel, about a minute). Mind item F.
2. Search the new positions before and after the pass. The scripts are in `temp/threat-check/disagree-triage/`
   (gitignored): `deep_b.py` for the searches, `asked_b.py` for "asked today", `size_b.py` for the sizes.
3. Add a row and an analysis, and update the status counts and the "last read" line.
4. This repository is public: no user ids or names, and other trainers' comments in our own words.
