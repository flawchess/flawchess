# Threat Check: rule candidates from the overlay review (2026-12-10)

Six rule candidates from the threat-arrow review (`.planning/phases/273-threat-check-mvp/overlay-review.md`),
graded against the owner's earlier labels, the recorded questions and the review's own examples. All six
were switches on `GraderRules`, off in the registry, when this was measured.

**Since then (D-69, 2026-12-10):** candidates 1, 2, 3 and 5 are in the registry, 4 was removed and 6 stays
a variant. `uv run python scripts/threat_check/measure_rules.py` now prints the same comparison from the
other side (the registry against "before D-69" and against each rule switched off); the numbers below are
the ones measured before the switch.

| # | candidate | switch | from example |
|---|---|---|---|
| 1 | A delay that stands out is exempt only next to a win it costs at least as much as | `delay_exempt_needs_cost` | Rfd8 behind Qxc3, b4 behind Nc7+ |
| 2 | A move is never the delay of a move that takes its pieces later | `same_pieces_outrank` | Nd3+ in front of Bxd2+ |
| 3 | A capture that pays by the static exchange needs the plain bar (0.15 ES), not the stand-out margin | `capture_plain_bar` | Qxc2 not shown |
| 4 | An engine-only line next to a forced win must cost 0.03 (0.05) more than it | `forced_floor_margin` | Rad8, shown in 1 run of 3 |
| 5 | A quiet parry that then takes what was loose before, for no more than it was worth, is no threat | `parry_forced` | Ba5 |
| 6 | An engine-only line that plays a forced win on one of the next two moves is no threat | `engine_delay` | O-O with Qe4+ later |

## Result

**Labels.** The registry gives the owner's key in 18 of the 24 positions of the second sheet (R5) and in 5
of the 7 first-sheet positions with a named key, and the labelled verdict in 25 of 43 first-sheet
positions. Candidates 1, 2, 3 and 5 change none of these. Candidates 4 and 6 each drop Rc8 in R5.19
(labelled ok with the key Qxh1, Rc8; Rc8 hits the queen and Qxh1 follows a move later, the same shape as
Rfd8 in the review's example 5).

**Recorded questions** (1,740, of them 363 anchors; changes are against the registry):

| variant | threat | unclear | none | verdict changes | keys changed | moves out | moves in | anchor reply in key |
|---|---|---|---|---|---|---|---|---|
| registry | 879 | 155 | 706 | - | 0 | 0 | 0 | 81 |
| 1 delay exempt needs cost | 879 | 155 | 706 | - | 23 | 24 | 0 | 81 |
| 2 same pieces outrank | 879 | 155 | 706 | - | 1 | 1 | 0 | 81 |
| 3 capture at the plain bar | 893 | 141 | 706 | unclear>threat 14 | 19 | 0 | 19 | 83 |
| 4 forced floor +0.03 | 879 | 155 | 706 | - | 4 | 4 | 0 | 81 |
| 4b forced floor +0.05 | 879 | 155 | 706 | - | 6 | 6 | 0 | 81 |
| 5 parry on forced wins | 879 | 155 | 706 | - | 2 | 2 | 1 | 81 |
| 6 engine line delays a win | 879 | 155 | 706 | - | 3 | 3 | 0 | 81 |
| all six (floor +0.03) | 893 | 141 | 706 | unclear>threat 14 | 48 | 32 | 18 | 82 |
| 1, 2, 3 and 5 | 893 | 141 | 706 | unclear>threat 14 | 43 | 26 | 20 | 83 |
| all but 3 | 879 | 155 | 706 | - | 31 | 32 | 1 | 81 |
| all but 6 | 893 | 141 | 706 | unclear>threat 14 | 46 | 30 | 18 | 82 |

**The review's examples**, graded live, three engine runs each (7 positions, 21 runs; a run counts when
the key is the owner's):

| variant | runs right |
|---|---|
| registry | 7 of 21 |
| 1 delay exempt needs cost | 14 of 21 |
| 2 same pieces outrank | 8 of 21 |
| 3 capture at the plain bar | 10 of 21 |
| 4 forced floor +0.03 | 7 of 21 |
| 4b forced floor +0.05 | 7 of 21 |
| 5 parry on forced wins | 10 of 21 |
| 6 engine line delays a win | 7 of 21 |
| all six (floor +0.03) | 21 of 21 |
| 1, 2, 3 and 5 | 21 of 21 |
| all but 3 | 18 of 21 |
| all but 6 | 21 of 21 |

**Reading.** 1, 2, 3 and 5 together give the owner's key in all 21 runs and leave every earlier label as
it was. 4 is not worth having: every move it drops is one the engine rates above the forced win (its
six drops at +0.05 include Qa5+ at 0.34 next to a pawn win at 0.31, the case D-63 kept the engine test
for), and it fixed none of the examples. 6 fixed none of the examples in these runs (O-O did not show in
any of them) and one of its three drops is a queen trade in front of a capture, which the owner called a
threat of its own on the R5 sheet (R5.11, R5.14).

Open in the result: about ten of the 24 moves candidate 1 drops are not the same win a move later but a
second, smaller idea next to a bigger one (section A below: 1, 6, 7, 12, 16, 17, 18, 19, 23, 25).

## Spot-check: every recorded key that candidates 1, 2, 3 and 5 change

43 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>`
for a move that leaves and is a threat of its own, `drop <move>` for a move that joins and is none, and a
comment after `#`.

## A. A move leaves the key (fixes 1, 2 and 5)

### 1. `seed-233` (fix 1)

Black to move, ES 0.74. [If Black passes](https://lichess.org/analysis/standard/3rr1k1/pq3pB1/7p/2p3b1/Q2p2R1/8/PP3PPP/3R2K1_w_-_-_1_29?color=black)

Key now: Bxh6, Bf6. Leaves: **Bf6**. Joins: **-**. Key after: Bxh6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxh6 | threat | 0.525 | 3 | Bxh6 Re4 Rxe4 Qxe4 Bxg5 Rd5 Bc1 |
| Bf6 | near (delay) | 0.484 | 2 | Bf6 Kf8 Bxd8 Rxd8 Qc2 Qc8 Re4 |
| h4 | near | 0.154 | - | h4 Qc8 Bf6 Qxg4 Bxd8 Rxd8 hxg5 |

Label: 

### 2. `seed-381` (fix 1)

Black to move, ES 0.69. [If Black passes](https://lichess.org/analysis/standard/r4r1k/p1p3pp/b2p1q2/2pQp3/R7/P1P2N2/2P2PPP/4R1K1_w_-_-_4_18?color=black)

Key now: Rxa6, Qc6. Leaves: **Qc6**. Joins: **-**. Key after: Rxa6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxa6 | threat | 0.474 | 3 | Rxa6 Rae8 Ra4 Qg6 Qe4 Qf7 Qe2 |
| Qc6 | near (delay) | 0.420 | 2 | Qc6 Qg6 Rxa6 Qxc2 Ra4 d5 Rxe5 |
| c4 | near (delay) | 0.206 | 2 | c4 Rae8 Rxa6 e4 h3 exf3 Rxe8 |

Label: 

### 3. `seed-534` (fix 2)

White to move, ES 0.32. [If White passes](https://lichess.org/analysis/standard/6k1/8/2b1p3/1p1r1p1p/2p3pP/2PnKPP1/6B1/1R3N2_b_-_-_9_33?color=white)

Key now: Re5+, gxf3. Leaves: **Re5+**. Joins: **-**. Key after: gxf3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Re5+ | near (delay) | 0.230 | 1 | Re5+ Kd4 Rd5+ Ke3 gxf3 Bxf3 Re5+ |
| gxf3 | threat | 0.223 | 1 | gxf3 Bxf3 Re5+ Kd4 Bxf3 Nd2 Bc6 |
| Rd8 | near | 0.163 | - | Rd8 Ra1 e5 Ra6 f4+ Ke2 e4 |
| Rd6 | near | 0.159 | - | Rd6 Ke2 f4 fxg4 Bxg2 Rxb5 hxg4 |

Label: 

### 4. `seed-610` (fix 1)

Black to move, ES 0.47. [If Black passes](https://lichess.org/analysis/standard/r3r1k1/2p1qppp/p3bn2/1p3P2/4P1P1/1PP1Q2P/P1B2R2/R1B3K1_w_-_-_1_24?color=black)

Key now: fxe6, g5. Leaves: **g5**. Joins: **-**. Key after: fxe6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| fxe6 | threat | 0.299 | 2 | fxe6 Qxe6 Qf3 h5 gxh5 Nxe4 Bxe4 |
| g5 | near (delay) | 0.295 | 2 | g5 Nh5 fxe6 fxe6 Bd2 Rf8 Raf1 |

Label: 

### 5. `seed-795` (fix 1)

Black to move, ES 0.70. [If Black passes](https://lichess.org/analysis/standard/r3q3/p2nkp1p/2p1b3/3p4/Pb1P1Q2/2P3PP/1B3PB1/R5K1_w_-_-_1_26?color=black)

Key now: cxb4, Qh4+, Qg5+. Leaves: **Qg5+, Qh4+**. Joins: **-**. Key after: cxb4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| cxb4 | threat | 0.490 | 3 | cxb4 Nb6 b5 Nc4 Qh4+ Kd7 bxc6+ |
| Qh4+ | near (delay) | 0.479 | 3 | Qh4+ Kf8 cxb4 Kg8 Bc1 Nf8 Bh6 |
| Qg5+ | near (delay) | 0.373 | 3 | Qg5+ f6 Qg7+ Qf7 Qxf7+ Kxf7 cxb4 |
| Re1 | near | 0.171 | - | Re1 Bd6 Qh4+ Nf6 f4 Qb8 Re2 |

Label: 

### 6. `seed-801` (fix 1)

White to move, ES 0.65. [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/pp2ppbp/2np2p1/6Bn/2pP4/P1NBPN2/1PP2PPP/R2Q1RK1_b_-_-_1_10?color=white)

Key now: cxd3, h6. Leaves: **h6**. Joins: **-**. Key after: cxd3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| cxd3 | threat | 0.448 | 2 | cxd3 cxd3 Bg4 h3 Bxf3 Qxf3 f5 |
| h6 | near (delay) | 0.391 | 1 | h6 Bxe7 Nxe7 Bxc4 d5 Ba2 a6 |
| Nxd4 | near | 0.178 | - | Nxd4 Nxd4 cxd3 Qxd3 h6 Bh4 g5 |

Label: 

### 7. `seed-832` (fix 1)

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/rnbq1rk1/pp2bppp/5n2/3pp3/2BP4/P1N1BN1P/1PP2PP1/R2Q1RK1_b_-_-_1_11?color=white)

Key now: exd4, e4, dxc4. Leaves: **e4**. Joins: **-**. Key after: exd4, dxc4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| exd4 | threat | 0.354 | 2 | exd4 Nxd5 Nxd5 Nxd4 Nc6 Qh5 Nxd4 |
| e4 | near (delay) | 0.317 | 1 | e4 Bxd5 Nxd5 Nxe4 Bf5 Ng3 Nxe3 |
| dxc4 | threat | 0.326 | 2 | dxc4 dxe5 Qxd1 Raxd1 Nfd7 Nd2 Nxe5 |

Label: 

### 8. `seed-1162` (fix 5)

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/rnbq1k1r/1pp3p1/p4n1p/4P3/3N4/1Q6/PP4PP/RNB2RK1_w_-_-_1_14?color=black)

Key now: Qb4+. Leaves: **Qb4+**. Joins: **Be3**. Key after: Be3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Be3 | threat | 0.396 | 1 | Be3 Qe7 exf6 gxf6 Nd2 Kg7 Qc3 |
| exf6 | near | 0.383 | - | exf6 gxf6 Qe3 Nc6 Nxc6 bxc6 Nc3 |
| Qb4+ | quiet | - | 2 | Qb4+ Kg8 exf6 gxf6 Nf5 |

Label: 

### 9. `anchor-1935422-69` (fix 1)

Black to move, ES 0.38. [If Black passes](https://lichess.org/analysis/standard/1k6/p1p1R1pp/1p3p2/6r1/8/3r4/P1R4P/4KB2_w_-_-_12_36?color=black)

Key now: Bxd3, Re8+. Leaves: **Re8+**. Joins: **-**. Key after: Bxd3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxd3 | threat | 0.296 | 5 | Bxd3 Rg1+ Kf2 Rg5 Re8+ Kb7 Be4+ |
| Re8+ | near (delay) | 0.288 | 5 | Re8+ Kb7 Bxd3 c5 Bb5 Rg1+ Kf2 |
| h4 | near | 0.237 | 1 | h4 Rg1 Kf2 Rxf1+ Kxf1 Rd4 Rcxc7 |

Label: 

### 10. `anchor-1373144-47` (fix 1)

Black to move, ES 0.40. [If Black passes](https://lichess.org/analysis/standard/2r2r1k/p2Np1bp/2p1Qpp1/3pP3/3P1P2/1P5R/4q1PP/5RK1_w_-_-_8_25?color=black)

Key now: Nxf8, Qxe7. Leaves: **Qxe7**. Joins: **-**. Key after: Nxf8.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxf8 | threat | 0.183 | 3 | Nxf8 Rxf8 Qxe7 Qe4 e6 Qe2 f5 |
| Qxe7 | near (delay) | 0.178 | 2 | Qxe7 Qe4 Nxf8 Rxf8 e6 Qe2 f5 |

Label: 

### 11. `anchor-1120856-80` (fix 3, 5)

White to move, ES 0.50. [If White passes](https://lichess.org/analysis/standard/2k5/pp2R1p1/q6p/8/P4P2/3Rn1P1/1P2K2P/1r6_b_-_-_20_41?color=white)

Key now: Nd5, Nf5. Leaves: **Nd5**. Joins: **Rxb2+**. Key after: Rxb2+, Nf5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxb2+ | threat | 0.461 | - | Rxb2+ Kxe3 Qb6+ Rd4 Rb3+ Ke4 Qg6+ |
| Nd5 | quiet (parry) | 0.454 | 1 | Nd5 Re8+ Kc7 Kd2 Qc4 Rxd5 Qxd5+ |
| Nf5 | threat | 0.438 | 2 | Nf5 Re8+ Kc7 Kd2 Rxb2+ Kc3 Rxh2 |
| Re1+ | near | 0.437 | - | Re1+ Kxe1 Qxd3 a5 Qf1+ Kd2 Qd1+ |

Label: 

### 12. `anchor-2242961-51` (fix 1)

Black to move, ES 0.53. [If Black passes](https://lichess.org/analysis/standard/5r2/2p1k1pR/4p2b/p2pP3/6P1/P2B4/1PP2r2/3K3R_w_-_-_1_27?color=black)

Key now: R1xh6, g5. Leaves: **g5**. Joins: **-**. Key after: R1xh6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| R1xh6 | threat | 0.359 | 3 | R1xh6 Rg2 Rxg7+ Kd8 Rhh7 d4 Rh1 |
| g5 | near (delay) | 0.347 | 3 | g5 Bxg5 Rxg7+ R8f7 Rxg5 c5 Be2 |

Label: 

### 13. `anchor-2759622-80` (fix 1)

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r7/8/b5p1/4k2p/P2R3P/6P1/5r2/R1BK4_b_-_-_2_41?color=white)

Key now: Kxd4, Rf1+. Leaves: **Rf1+**. Joins: **-**. Key after: Kxd4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Kxd4 | threat | 0.388 | 5 | Kxd4 Bg5 Rf1+ Kd2 Rxa1 Bf6+ Ke4 |
| Rf1+ | near (delay) | 0.384 | 5 | Rf1+ Kd2 Kxd4 Bb2+ Ke4 Rxf1 Bxf1 |

Label: 

### 14. `anchor-2560808-31` (fix 1)

Black to move, ES 0.53. [If Black passes](https://lichess.org/analysis/standard/2r2rk1/pp1n1ppp/1qp1b3/2bp3n/3PP3/5N1P/PPQNBPP1/R1B2RK1_w_-_-_1_17?color=black)

Key now: dxc5, exd5. Leaves: **exd5**. Joins: **-**. Key after: dxc5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| dxc5 | threat | 0.340 | 2 | dxc5 Nxc5 Ng5 Nf4 Ndf3 Nxe2+ Qxe2 |
| exd5 | near (delay) | 0.314 | 2 | exd5 cxd5 Ng5 g6 dxc5 Nxc5 Bxh5 |
| Ng5 | near | 0.170 | - | Ng5 Nf4 exd5 Nxe2+ Kh1 g6 dxe6 |

Label: 

### 15. `anchor-1935422-69-lead3` (fix 1)

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/1k6/p1p1R1pp/1p3p2/6r1/8/7B/P2rRK1P/8_w_-_-_6_33?color=black)

Key now: Rxd2, Re8+. Leaves: **Re8+**. Joins: **-**. Key after: Rxd2.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxd2 | threat | 0.414 | 5 | Rxd2 b5 Bg2 a6 Re6 Rxg2+ Kxg2 |
| Re8+ | near (delay) | 0.403 | 5 | Re8+ Kb7 Bc8+ Kc6 Rxd2 Rh5 Kf1 |

Label: 

### 16. `anchor-1108803-58-lead4` (fix 1)

White to move, ES 0.74. [If White passes](https://lichess.org/analysis/standard/r2r2k1/p5p1/2Q1Rn1p/3n4/3q4/B2B4/P4PPP/4R1K1_b_-_-_1_26?color=white)

Key now: Qxd3, Rac8. Leaves: **Rac8**. Joins: **-**. Key after: Qxd3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Qxd3 | threat | 0.529 | 3 | Qxd3 Bb2 Rac8 Qa4 Rd7 h3 Kh7 |
| Rac8 | near (delay) | 0.391 | 2 | Rac8 Qb5 Nc7 Qc4 Nxe6 Qxe6+ Kh8 |
| Rdc8 | near | 0.248 | - | Rdc8 Qa6 Nc7 Rd6 Qc3 Qc4+ Ncd5 |

Label: 

### 17. `anchor-2217040-40-lead5` (fix 1)

White to move, ES 0.54. [If White passes](https://lichess.org/analysis/standard/3rk1r1/1b2bpBp/p3p3/1p6/1P2p3/4P1P1/P1P1NP1P/R4RK1_b_-_-_2_16?color=white)

Key now: Rxg7, Rd2. Leaves: **Rd2**. Joins: **-**. Key after: Rxg7.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxg7 | threat | 0.354 | 3 | Rxg7 a4 bxa4 Rxa4 Bc6 Ra2 Bb5 |
| Rd2 | near (delay) | 0.295 | 3 | Rd2 a4 bxa4 Bd4 Rxe2 Rfc1 e5 |
| f6 | near | 0.253 | 1 | f6 Bh6 e5 a4 bxa4 Rxa4 Rg6 |

Label: 

### 18. `anchor-395201-54-lead1` (fix 1)

White to move, ES 0.73. [If White passes](https://lichess.org/analysis/standard/2r3k1/bb2qpp1/p2p3p/3Bp3/1P1nP2N/P5Q1/5PPP/2R2RK1_b_-_-_7_27?color=white)

Key now: Ne2+, Rxc1. Leaves: **Rxc1**. Joins: **-**. Key after: Ne2+.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Ne2+ | threat | 0.596 | 6 | Ne2+ Kh1 Rxc1 Rxc1 Nxg3+ fxg3 Bxd5 |
| Rxc1 | near (delay) | 0.582 | 5 | Rxc1 Qg4 Rxf1+ Kxf1 Bxd5 exd5 Kh7 |

Label: 

### 19. `anchor-411320-51-lead5` (fix 1)

Black to move, ES 0.51. [If Black passes](https://lichess.org/analysis/standard/2r1r1k1/p4ppp/1pp3q1/3p4/3P2n1/4PNPP/PP3PQ1/R4RK1_w_-_-_1_22?color=black)

Key now: hxg4, Nh4. Leaves: **Nh4**. Joins: **-**. Key after: hxg4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| hxg4 | threat | 0.316 | 2 | hxg4 Qxg4 Rac1 h5 Rc3 g5 Rfc1 |
| Nh4 | near (delay) | 0.282 | 2 | Nh4 Nxe3 fxe3 Qg5 Nf5 Rc7 h4 |

Label: 

### 20. `anchor-1933845-55-lead1` (fix 1)

Black to move, ES 0.56. [If Black passes](https://lichess.org/analysis/standard/r4rk1/5pp1/p1Rq3p/1p1PpP1B/4P1QP/8/6P1/7K_w_-_-_4_28?color=black)

Key now: Rxd6, f6. Leaves: **f6**. Joins: **-**. Key after: Rxd6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxd6 | threat | 0.480 | 9 | Rxd6 Kh8 f6 g5 Kh2 b4 Qd7 |
| f6 | near (delay) | 0.459 | 8 | f6 Qxf6 Rxf6 a5 Rxf7 Rxf7 Qe6 |
| Bxf7+ | near | 0.422 | 7 | Bxf7+ Rxf7 Rxd6 h5 Qg6 a5 Ra6 |
| Qg3 | near | 0.260 | - | Qg3 Qd7 Rxh6 Qc8 Rc6 Qb7 f6 |

Label: 

### 21. `anchor-553072-65-lead2` (fix 1)

Black to move, ES 0.67. [If Black passes](https://lichess.org/analysis/standard/3r2k1/2p4p/b2p1b2/2pP1NP1/p4P2/r6P/2B3K1/1RR5_w_-_-_1_32?color=black)

Key now: gxf6, Nh6+. Leaves: **Nh6+**. Joins: **-**. Key after: gxf6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| gxf6 | threat | 0.378 | 3 | gxf6 Kf7 Ra1 Rxa1 Rxa1 Bb5 Ne3 |
| Nh6+ | near (delay) | 0.231 | 2 | Nh6+ Kg7 Nf5+ Kf7 gxf6 Re8 Re1 |
| Re1 | near | 0.173 | - | Re1 Bc3 Re3 Kf8 Ne7 Bb2 Re6 |

Label: 

### 22. `anchor-553072-65-lead3` (fix 1)

Black to move, ES 0.67. [If Black passes](https://lichess.org/analysis/standard/3r2k1/2p4p/b2p1b2/2pP1N2/p4PP1/Pr5P/2B3K1/1RR5_w_-_-_3_31?color=black)

Key now: Bxb3, Nh6+. Leaves: **Nh6+**. Joins: **-**. Key after: Bxb3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxb3 | threat | 0.443 | 3 | Bxb3 axb3 Rxb3 Kf8 g5 Bh8 Kf3 |
| Nh6+ | near (delay) | 0.418 | 3 | Nh6+ Kg7 Bxb3 axb3 Nf5+ Kg6 Rxb3 |
| g5 | near | 0.324 | - | g5 Bb2 Re1 Bc3 Re7 Rxb1 Bxb1 |
| Rxb3 | near | 0.157 | 1 | Rxb3 axb3 Bxb3 Bd3 Bc2 Bb2 Rb1 |

Label: 

### 23. `anchor-93902-26-lead4` (fix 1)

White to move, ES 0.55. [If White passes](https://lichess.org/analysis/standard/r2qkb1r/pp2p1pp/2n2n2/1Bp5/3p4/2N4P/PPPP1PP1/R1BQK2R_b_KQkq_-_1_10?color=white)

Key now: dxc3, Qb6. Leaves: **Qb6**. Joins: **-**. Key after: dxc3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| dxc3 | threat | 0.309 | 2 | dxc3 O-O e5 dxc3 Qxd1 Rxd1 Be7 |
| Qb6 | near (delay) | 0.261 | 1 | Qb6 Bxc6+ Qxc6 Ne2 Qxg2 Rg1 Qxh3 |

Label: 

### 24. `anchor-823189-31-lead4` (fix 1)

Black to move, ES 0.53. [If Black passes](https://lichess.org/analysis/standard/r2q2k1/ppp1brpp/3p4/4Nb2/2Q5/6B1/PPP2PPP/RN2K2R_w_KQ_-_1_13?color=black)

Key now: Qxf7+, Nxf7. Leaves: **Nxf7**. Joins: **-**. Key after: Qxf7+.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Qxf7+ | threat | 0.473 | 6 | Qxf7+ Kh8 Qxf5 dxe5 Nc3 Bg5 Qd3 |
| Nxf7 | near (delay) | 0.429 | 6 | Nxf7 d5 Qf4 Qd7 Ne5 g5 Qd2 |

Label: 

### 25. `anchor-1900603-20-lead1` (fix 1)

White to move, ES 0.46. [If White passes](https://lichess.org/analysis/standard/rnbqr1k1/ppp2ppp/8/3n4/3P4/6P1/P1P1NPBP/R1BQK2R_b_KQ_-_2_10?color=white)

Key now: Nc3, Bg4. Leaves: **Bg4**. Joins: **-**. Key after: Nc3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nc3 | threat | 0.255 | 3 | Nc3 Qd3 Nxe2 Be3 Nxd4 O-O-O c5 |
| Bg4 | near (delay) | 0.250 | 2 | Bg4 Be3 Nxe3 fxe3 Rxe3 O-O Rxe2 |

Label: 


## B. A capture joins the key (fix 3)

### 26. `seed-18` (fix 3)

Black to move, ES 0.68. [If Black passes](https://lichess.org/analysis/standard/6k1/7p/p5p1/3p4/2PP4/4b2P/P1r5/R4B1K_w_-_-_1_43?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **cxd5**. Key after: cxd5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| cxd5 | threat | 0.182 | - | cxd5 Rd2 Rb1 Rxd4 Re1 Bh6 Re8+ |
| Re1 | near | 0.165 | - | Re1 Bd2 Re8+ Kf7 Rc8 Bf4 Rc6 |
| c5 | near | 0.161 | - | c5 Bxd4 Rd1 Bxc5 Rxd5 a5 a4 |

Label: 

### 27. `seed-52` (fix 3)

White to move, ES 0.40. [If White passes](https://lichess.org/analysis/standard/r2qkbr1/ppp1pp2/1n3p1p/8/2BPb3/2P2N2/PP4PP/RN1Q1RK1_b_q_-_5_11?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **Nxc4**. Key after: Nxc4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxc4 | threat | 0.180 | - | Nxc4 Qa4+ Qd7 Qxc4 Qg4 Qe2 Bd3 |

Label: 

### 28. `seed-97` (fix 3)

White to move, ES 0.73. [If White passes](https://lichess.org/analysis/standard/2k1rr2/p6b/1p2p3/2p2qpp/P1PpN3/5P2/1P2Q1R1/R2K4_b_-_-_3_37?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **Qxf3**. Key after: Qxf3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| d3 | near | 0.564 | - | d3 Qe3 Qxf3+ Qxf3 Rxf3 Nd6+ Kd8 |
| Qxf3 | threat | 0.560 | - | Qxf3 Nd6+ Kd8 Rg1 Qxe2+ Kxe2 Re7 |
| Kd7 | near | 0.528 | - | Kd7 Nxg5 Rg8 f4 Qd3+ Qxd3 Bxd3 |
| Qh3 | near | 0.524 | - | Qh3 Rf2 Qh1+ Rf1 Bxe4 Rxh1 Bxf3 |

Label: 

### 29. `seed-602` (fix 3)

White to move, ES 0.68. [If White passes](https://lichess.org/analysis/standard/2kr3r/1ppqn1p1/p1n1pp1p/4Pb2/2Pp1P2/PQ1P2P1/P3NBBP/R3K2R_b_KQ_-_1_14?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **fxe5**. Key after: fxe5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Na5 | near | 0.301 | - | Na5 Qc2 fxe5 Rb1 Nec6 O-O Qe7 |
| fxe5 | threat | 0.232 | - | fxe5 Rb1 Qd6 O-O b6 Be1 exf4 |
| Rdf8 | near | 0.221 | - | Rdf8 exf6 gxf6 O-O e5 Be1 Bg4 |
| Rde8 | near | 0.191 | - | Rde8 O-O fxe5 fxe5 Na5 Qc2 c5 |

Label: 

### 30. `seed-812` (fix 3)

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/5Q2/p6p/5b2/5q1k/3p1PN1/1PpP4/P1P4P/4R1K1_w_-_-_1_30?color=black)

Key now: Nxf6+. Leaves: **-**. Joins: **Qxf6**. Key after: Nxf6+, Qxf6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxf6+ | threat | 0.463 | 2 | Nxf6+ Kg6 Qe8+ Kxf6 Qf8+ Kg6 Qxf5+ |
| Qxf6 | threat | 0.463 | - | Qxf6 Kxg4 Qxf5+ Kxf5 Re4 h5 Kf2 |
| Re5 | near (delay) | 0.459 | 1 | Re5 Kxg4 Rxf5 Kxf5 Qf7 h6 Kf1 |

Label: 

### 31. `seed-1350` (fix 3)

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/r5k1/p2b2bp/q1p2pp1/2B5/3Pp3/1P6/P2N1PPP/2RQ2K1_w_-_-_2_22?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **Nxe4**. Key after: Nxe4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxe4 | threat | 0.153 | - | Nxe4 Re8 Nd6 Re6 Ra1 Bf8 Nc4 |

Label: 

### 32. `anchor-1627060-36` (fix 3)

White to move, ES 0.64. [If White passes](https://lichess.org/analysis/standard/1r2k1r1/1b1n2pp/p2b2n1/1p6/8/1BP1B3/PP3PPP/RN2K2R_b_KQ_-_1_19?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **Bxg2**. Key after: Bxg2.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxg2 | threat | 0.340 | - | Bxg2 Rg1 Nh4 Nd2 Rf8 O-O-O Be7 |
| Nh4 | near | 0.314 | - | Nh4 O-O Rf8 f3 Ne5 Nd2 Nf5 |

Label: 

### 33. `anchor-682681-85` (fix 3)

Black to move, ES 0.34. [If Black passes](https://lichess.org/analysis/standard/8/3k4/6Bp/1P4p1/2P1pPP1/7P/3b1K2/8_w_-_-_1_44?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **Bxe4**. Key after: Bxe4.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxe4 | threat | 0.166 | - | Bxe4 gxf4 Kf3 Be3 Bd3 Kd6 h4 |

Label: 

### 34. `anchor-1618379-72` (fix 3)

White to move, ES 0.70. [If White passes](https://lichess.org/analysis/standard/6rk/p1r2q1p/2P1pp2/8/P4Q2/1P6/5BPP/5RK1_b_-_-_2_37?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **Rxc6**. Key after: Rxc6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| e5 | near | 0.244 | - | e5 Qf3 Rgc8 Bh4 f5 Qxf5 Qxf5 |
| Qg6 | near | 0.242 | - | Qg6 Qf3 e5 Rc1 Rgc8 h3 e4 |
| Qg7 | near | 0.222 | - | Qg7 Qf3 Rgc8 Bh4 f5 Rc1 Qd4+ |
| Rxc6 | threat | 0.212 | - | Rxc6 Bh4 Rg6 Bxf6+ Kg8 Qb8+ Qf8 |

Label: 

### 35. `anchor-96844-29` (fix 3)

Black to move, ES 0.65. [If Black passes](https://lichess.org/analysis/standard/q4rk1/pp4pp/2n5/2bpp1P1/5P1P/3P2n1/PPP3B1/RNBQK2R_w_KQ_-_3_16?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **Bxd5+**. Key after: Bxd5+.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bxd5+ | threat | 0.325 | - | Bxd5+ Kh8 Bxc6 exf4 Qf3 bxc6 Rh2 |
| Qf3 | near | 0.316 | - | Qf3 Qe8 Qxd5+ Kh8 f5 Qe7 Rh3 |
| Qg4 | near | 0.314 | - | Qg4 exf4 Kd1 Nxh1 Bxh1 f3 Bxf3 |
| Nc3 | near | 0.305 | - | Nc3 exf4 Qf3 Nd4 Qxd5+ Kh8 Qxc5 |

Label: 

### 36. `anchor-111696-28` (fix 3)

White to move, ES 0.74. [If White passes](https://lichess.org/analysis/standard/r1bqk2r/5pbp/p4np1/1p4N1/3p1B2/1PN5/1PP2PPP/R2Q1RK1_b_kq_-_1_15?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **dxc3**. Key after: dxc3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| dxc3 | threat | 0.365 | - | dxc3 Qxd8+ Kxd8 Nxf7+ Ke7 Nxh8 cxb2 |
| O-O | near | 0.314 | - | O-O Nxb5 Bg4 f3 Nd5 Bc1 axb5 |
| Bg4 | near | 0.276 | - | Bg4 Re1+ Kf8 Ne2 h6 Nf3 Bxf3 |
| Bb7 | near | 0.228 | - | Bb7 Re1+ Kf8 Nce4 Nxe4 Nxe4 Bxe4 |

Label: 

### 37. `anchor-829521-27` (fix 3)

Black to move, ES 0.65. [If Black passes](https://lichess.org/analysis/standard/r1bqr1k1/2p2ppp/p1NpnP2/1p6/8/BQP5/P1PP1PPP/R3KB1R_w_KQ_-_2_15?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **Nxd8**. Key after: Nxd8.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxd8 | threat | 0.515 | - | Nxd8 Nc5+ Kd1 Nxb3 axb3 Rxd8 fxg7 |
| Ne7+ | near | 0.419 | - | Ne7+ Kf8 O-O-O Bb7 Nd5 Kg8 Re1 |
| Be2 | near | 0.378 | - | Be2 Qxf6 O-O-O Ng5 Qd5 Rxe2 Nd4 |
| O-O-O | near | 0.369 | - | O-O-O Qxf6 Qd5 Bb7 Ne7+ Qxe7 Qxb7 |

Label: 

### 38. `anchor-1616376-34` (fix 3)

White to move, ES 0.39. [If White passes](https://lichess.org/analysis/standard/rB2k2r/p3n1pp/1p3p2/3p4/8/2Pb4/P1P2PPP/R3R1K1_b_kq_-_1_18?color=white)

Key now: Bxc2. Leaves: **-**. Joins: **Rxb8**. Key after: Rxb8, Bxc2.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Rxb8 | threat | 0.232 | - | Rxb8 cxd3 Kd7 Re2 Rhe8 Rae1 Nc6 |
| Kd7 | near | 0.225 | - | Kd7 Bxa7 Rxa7 cxd3 Nc6 a4 Ra5 |
| Kf7 | near | 0.213 | - | Kf7 Bd6 Nf5 Ba3 Ba6 g4 Nh4 |
| Bxc2 | threat | - | 1 | Bxc2 Bc7 Rg8 Bd6 |

Label: 

### 39. `anchor-1611002-33` (fix 3)

Black to move, ES 0.68. [If Black passes](https://lichess.org/analysis/standard/r4rk1/pp3ppp/5q2/2bP4/4p1b1/1B2BNP1/PPQ2P1P/R4RK1_w_-_-_1_18?color=black)

Key now: Bxc5. Leaves: **-**. Joins: **Qxc5**. Key after: Qxc5, Bxc5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Qxc5 | threat | 0.511 | - | Qxc5 Bxf3 d6 Rad8 Rfd1 Rd7 Rd2 |
| Bxc5 | threat | - | 2 | Bxc5 exf3 Bxf8 Kxf8 |

Label: 

### 40. `anchor-114789-21-lead1` (fix 3)

Black to move, ES 0.48. [If Black passes](https://lichess.org/analysis/standard/r1bqk2r/p4pbp/1pn1p1p1/2pN4/3P4/4BN2/PPP2PPP/R2QKB1R_w_KQkq_-_1_11?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **dxc5**. Key after: dxc5.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bb5 | near | 0.264 | - | Bb5 Qxd5 c4 Qe4 d5 O-O Bxc6 |
| dxc5 | threat | 0.167 | - | dxc5 exd5 Bb5 Bb7 O-O O-O cxb6 |

Label: 

### 41. `anchor-2230789-37-lead3` (fix 3)

Black to move, ES 0.64. [If Black passes](https://lichess.org/analysis/standard/r4rk1/pp1b2bp/3p2p1/q2PPp2/3pP3/3P2P1/PP2N1BP/2RQ1RK1_w_-_-_1_17?color=black)

Key now: (none, unclear). Leaves: **-**. Joins: **exd6**. Key after: exd6.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| e6 | near | 0.364 | - | e6 Be8 Nf4 Qxa2 exf5 Rxf5 h4 |
| b4 | near | 0.287 | - | b4 Qxb4 Rb1 Qa4 e6 Qxd1 Rfxd1 |
| Nf4 | near | 0.268 | - | Nf4 dxe5 Ne6 Bh6 Nxf8 Be3+ Kh1 |
| exd6 | threat | 0.243 | - | exd6 fxe4 Rc7 Bg4 h3 Bxe2 Qxe2 |

Label: 

### 42. `anchor-1893116-54-lead3` (fix 3)

White to move, ES 0.64. [If White passes](https://lichess.org/analysis/standard/2r2rk1/p2p1ppp/b2q4/3P1N2/1p6/1P1NQ3/P4PPP/R2n2K1_b_-_-_1_25?color=white)

Key now: (none, unclear). Leaves: **-**. Joins: **Nxe3**. Key after: Nxe3.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Nxe3 | threat | 0.516 | - | Nxe3 Nxd6 Nxd5 Nxc8 Rxc8 Ne5 Nc3 |
| Bxd3 | near | 0.411 | - | Bxd3 Qxd3 Qe5 Rxd1 Rc3 Qb1 Kh8 |

Label: 

### 43. `anchor-2556734-52-lead2` (fix 3)

White to move, ES 0.75. [If White passes](https://lichess.org/analysis/standard/r2q3k/p1p3pB/1p1p3p/nP1n4/1b1P4/3N1P2/PBQ2P1P/2R3K1_b_-_-_4_25?color=white)

Key now: Bd2. Leaves: **-**. Joins: **Kxh7**. Key after: Bd2, Kxh7.

| move | after | cost (ES) | forced material | line |
|---|---|---|---|---|
| Bd2 | threat | 0.316 | - | Bd2 Be4 Bxc1 Bxc1 Qg8 Nf4 Nxf4 |
| Bc3 | near | 0.206 | - | Bc3 Bxc3 Nxc3 Qxc3 Kxh7 Qe1 Kh8 |
| Kxh7 | threat | 0.193 | - | Kxh7 Nxb4+ Kg8 Nxd5 Qg5+ Kh1 Qxd5 |
| Qh4 | near | 0.157 | - | Qh4 Be4 Re8 Nxb4 Qg5+ Kh1 Nxb4 |

Label: 

