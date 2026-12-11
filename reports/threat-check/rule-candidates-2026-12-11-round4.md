# Threat Check rule candidates, round 4 (2026-12-11)

Overlay review examples 16 and 19 (`.planning/phases/273-threat-check-mvp/overlay-review.md`, round 4).
Two candidates, switches on `GraderRules` that are off in the registry: `parry_a_move_later` and
`trade_reads_line`. Each sheet lists every recorded question (of 1,740) whose key or verdict the
candidate changes, graded from the committed recordings by `scripts/threat_check/measure_rules.py --sheet`.
No owner label changes under either (R5 16 of 24, named keys 6 of 7, verdicts 28 of 43, anchors with the
game reply in the key 85).

## Spot-check: every recorded key that "with: a parry a move later is a parry" changes

5 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `seed-419`

White to move, ES 0.69. [If White passes](https://lichess.org/analysis/standard/r5qr/pp1k2p1/1np1p1Q1/3nP1bp/3P4/2N3PB/PP3P1P/R4RK1_b_-_-_1_18?color=white)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Be7 | quiet | quiet | 0.405 | - | Be7 f4 Rh6 Qd3 h4 g4 Rh8 |
| Bd8 | quiet | quiet | 0.368 | - | Bd8 f4 Ne7 Qd3 Kc7 f5 exf5 |
| Nxc3 | near | quiet | 0.340 | - | Nxc3 bxc3 Be7 a4 h4 Bg4 Rh6 |
| Bd2 | quiet | quiet | 0.299 | - | Bd2 Ne4 Rh6 Nc5+ Ke7 Qc2 Bb4 |

Label: ok

### 2. `seed-804`

White to move, ES 0.46. [If White passes](https://lichess.org/analysis/standard/r2q1rk1/1pp1bppp/p1np1n2/3bp1B1/P1B1P3/3P1N1P/1PP2PP1/R2QK2R_b_KQ_-_1_10?color=white)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bxc4 | quiet | quiet | 0.331 | - | Bxc4 dxc4 Nxe4 h4 Qe8 Qd5 Nc5 |
| Be6 | quiet | quiet | 0.308 | - | Be6 Bxe6 fxe6 h4 Qd7 c3 Qe8 |
| Nxe4 | near | quiet | 0.185 | - | Nxe4 Bxe7 Nxe7 Bxd5 Nxf2 Bxf7+ Rxf7 |
| Bxe4 | quiet | quiet | 0.160 | - | Bxe4 Bxf6 Bxf3 Bxe7 Qxe7 Qxf3 Nd4 |

Label: ok

### 3. `seed-987`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r4rk1/1p1b1ppp/p7/8/1P3n2/P3B3/R4PPP/5RK1_b_-_-_1_22?color=white)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nd5 | quiet | quiet | 0.350 | - | Nd5 Bc5 Rfd8 a4 Nf4 Bb6 Rdc8 |
| Ng6 | quiet | quiet | 0.348 | - | Ng6 b5 axb5 Rd2 Bc6 Rfd1 Rfe8 |
| Ne6 | quiet | quiet | 0.346 | - | Ne6 Rd2 Bc6 Rc1 Rfe8 Bb6 Ba4 |
| Be6 | near | quiet | 0.343 | - | Be6 Rd2 Ng6 f4 Bc4 Rc1 b5 |

Label: ok

### 4. `seed-1281`

Black to move, ES 0.37. [If Black passes](https://lichess.org/analysis/standard/rn1q1rk1/pp3pbp/2p1p3/3p1Np1/3PnB2/2P1P2P/PP1NBPP1/R2QK2R_w_KQ_-_1_12?color=black)

Verdict: threat -> threat. Key now: Bxb8, Nxe4. Leaves: **Nxe4**. Joins: **-**. Key after: Bxb8.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxg7 | quiet | quiet | 0.228 | - | Nxg7 gxf4 Nh5 fxe3 Nxe4 dxe4 fxe3 |
| Bxb8 | threat | threat | 0.224 | - | Bxb8 exf5 Bh2 Qe7 O-O f4 Nxe4 |
| Nxe4 | threat | quiet | 0.210 | - | Nxe4 gxf4 Nxg7 Kxg7 Nc5 fxe3 O-O |
| Bxg5 | quiet | quiet | 0.057 | - | Bxg5 Qxg5 Nxe4 Qxf5 Ng3 Qg5 Nh5 |

Label: drop Bxb8 # it's a trade, I don't see a material win

### 5. `anchor-820226-25-lead1`

Black to move, ES 0.47. [If Black passes](https://lichess.org/analysis/standard/r2q1rk1/ppp1p2p/2n1bBp1/3n4/2B5/1P3N1P/P1PN1PP1/R2QK2R_w_KQ_-_1_13?color=black)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg5 | quiet | quiet | 0.341 | - | Bg5 Nf4 Bxe6+ Nxe6 Be3 Qd5 O-O |
| Bb2 | quiet | quiet | 0.334 | - | Bb2 Nf4 Bxe6+ Nxe6 Qe2 Qd5 Qe3 |
| Bh4 | quiet | quiet | 0.316 | - | Bh4 b5 Bxd5 Qxd5 O-O g5 c4 |
| Bxd5 | near | quiet | 0.312 | - | Bxd5 Qxd5 Bb2 Bf5 Nc4 Qxd1+ Rxd1 |

Label: ok


## Spot-check: every recorded key that "with: a trade reads the search line" changes

11 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `seed-423`

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/r3k1nr/1p1nbpp1/p1pp2qp/3Pp3/P3P3/2N2N1P/1PP2PP1/R1BQK2R_b_KQkq_-_2_12?color=white)

Verdict: threat -> threat. Key now: Qxg2, cxd5. Leaves: **cxd5**. Joins: **-**. Key after: Qxg2.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg2 | threat | threat | 0.181 | 1 | Qxg2 Rg1 Qxh3 Rxg7 Ngf6 Rg3 Qh5 |
| cxd5 | threat | near (delay) | 0.174 | 1 | cxd5 Nxd5 Qxe4+ Ne3 Ngf6 c4 O-O |
| Nc5 | quiet (delay) | quiet (delay) | 0.143 | 1 | Nc5 dxc6 bxc6 Qe2 Qxg2 Rg1 Qxh3 |
| f5 | quiet | quiet | 0.077 | - | f5 exf5 Qxf5 Nd2 cxd5 Nxd5 Rc8 |

Label: ok

### 2. `seed-951`

Black to move, ES 0.38. [If Black passes](https://lichess.org/analysis/standard/2r1r1k1/3n1pb1/p2p3p/2qP1Np1/BpP1Pp2/7P/P2Q1PP1/2R1R1K1_w_-_-_2_31?color=black)

Verdict: threat -> threat. Key now: Bxd7, Nxg7. Leaves: **Nxg7**. Joins: **-**. Key after: Bxd7.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bxd7 | threat | threat | 0.230 | 3 | Bxd7 Re5 Bxc8 Qxc8 Nxg7 Kxg7 c5 |
| Nxg7 | threat | near (delay) | 0.223 | 3 | Nxg7 Kxg7 Bxd7 Re5 Bxc8 Qxc8 f3 |
| Nxh6+ | quiet (delay) | quiet (delay) | 0.121 | 3 | Nxh6+ Bxh6 Bxd7 Bg7 e5 Bxe5 Qd1 |
| a3 | quiet | quiet | 0.114 | - | a3 Bc3 Qd1 Nf6 Bxe8 Rxe8 axb4 |
| e5 | quiet | quiet | - | 1 | e5 Nxe5 Bxe8 Rxe8 |

Label: ok

### 3. `anchor-1596237-27`

Black to move, ES 0.45. [If Black passes](https://lichess.org/analysis/standard/r4rk1/1ppq1ppp/pbnp4/3NPb2/1PPP1Bn1/P4N2/4B1PP/R2Q1RK1_w_-_-_1_15?color=black)

Verdict: threat -> threat. Key now: exd6. Leaves: **-**. Joins: **Nxb6**. Key after: Nxb6, exd6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| exd6 | threat | threat | 0.265 | 1 | exd6 Be4 Nxb6 cxb6 d5 Na7 h3 |
| Nxb6 | near (delay) | threat | 0.257 | 1 | Nxb6 cxb6 h3 dxe5 hxg4 exf4 gxf5 |
| b5 | near | near | 0.174 | - | b5 Ne7 Nxb6 cxb6 h3 Ng6 hxg4 |
| c5 | near | near | 0.158 | - | c5 dxe5 dxe5 Ba7 Bc4 Be6 Qd3 |

Label: ok

### 4. `anchor-237054-39`

Black to move, ES 0.69. [If Black passes](https://lichess.org/analysis/standard/r4rk1/3n1p1p/p1p3pP/1p1p4/1q3B2/2bB1Q2/PP2RPP1/K2R4_w_-_-_4_21?color=black)

Verdict: threat -> threat. Key now: Bf5, Bxb5, bxc3. Leaves: **Bxb5**. Joins: **-**. Key after: Bf5, bxc3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bf5 | threat | threat | 0.419 | - | Bf5 Qa4 Bc2 Bxb2+ Kxb2 Qb4+ Ka1 |
| bxc3 | threat | threat | 0.407 | 2 | bxc3 Qxc3+ Kb1 Qf6 Be3 Qxf3 gxf3 |
| Rc1 | near (delay) | near (delay) | 0.184 | 1 | Rc1 Bh8 Rxc6 Rfc8 Rd6 Re8 a3 |
| Qg3 | near | near | 0.175 | - | Qg3 Bd4 Bd6 Nc5 Be5 Ne6 Bd6 |
| Bxb5 | threat | quiet (delay) | - | 1 | Bxb5 axb5 bxc3 Qc5 |

Label: ok

### 5. `anchor-971216-16`

White to move, ES 0.35. [If White passes](https://lichess.org/analysis/standard/r1b1k2r/pppp2pp/2q2n2/4p3/1b2P3/2N2N2/PPP2PPP/R2QKB1R_b_KQkq_-_3_9?color=white)

Verdict: threat -> threat. Key now: Bxc3+, Nxe4, Qxe4+. Leaves: **Qxe4+**. Joins: **-**. Key after: Bxc3+, Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| d5 | quiet (delay) | quiet (delay) | 0.072 | 1 | d5 Nd2 Bxc3 bxc3 Qxc3 Rb1 Nxe4 |
| Nxe4 | threat | threat | 0.070 | 2 | Nxe4 Nd2 Nxc3 Qh5+ Kd8 bxc3 Qxc3 |
| Bxc3+ | threat | threat | 0.067 | 2 | Bxc3+ bxc3 Nxe4 Bd3 Qxc3+ Nd2 Qxd2+ |
| Qxe4+ | threat | quiet (delay) | 0.044 | 1 | Qxe4+ Be2 Bxc3+ bxc3 O-O O-O d6 |
| Rg8 | quiet (delay) | quiet (delay) | - | 1 | Rg8 Nd2 Bxc3 bxc3 Nxe4 |
| Rf8 | quiet (delay) | quiet (delay) | - | 1 | Rf8 Nd2 Bxc3 bxc3 Nxe4 |
| Kf8 | quiet (delay) | quiet (delay) | - | 1 | Kf8 Nd2 Bxc3 bxc3 Nxe4 |
| Kd8 | quiet (delay) | quiet (delay) | - | 1 | Kd8 Ng5 Bxc3+ bxc3 Nxe4 |
| Ke7 | quiet (delay) | quiet (delay) | - | 1 | Ke7 Nd2 Bxc3 bxc3 Nxe4 |
| Rb8 | quiet (delay) | quiet (delay) | - | 1 | Rb8 Nd2 Bxc3 bxc3 Nxe4 |
| Qc5 | quiet | quiet | - | 1 | Qc5 Nd2 Bxc3 bxc3 Qxc3 |
| Ba5 | quiet (delay) | quiet (delay) | - | 1 | Ba5 Nd2 Bxc3 bxc3 Nxe4 |
| O-O | quiet (delay) | quiet (delay) | - | 1 | O-O Nd2 Bxc3 bxc3 Nxe4 |
| h6 | quiet (delay) | quiet (delay) | - | 1 | h6 Nd2 Bxc3 bxc3 Nxe4 |
| g6 | quiet (delay) | quiet (delay) | - | 1 | g6 Nd2 Bxc3 bxc3 Nxe4 |
| d6 | quiet | quiet | - | 1 | d6 Nd2 Bxc3 bxc3 Nxe4 |
| b6 | quiet (delay) | quiet (delay) | - | 1 | b6 Nd2 Bxc3 bxc3 Nxe4 |
| a6 | quiet (delay) | quiet (delay) | - | 1 | a6 Nd2 Bxc3 bxc3 Nxe4 |
| h5 | quiet (delay) | quiet (delay) | - | 1 | h5 Ng5 Bxc3+ bxc3 Nxe4 |
| g5 | quiet (delay) | quiet (delay) | - | 1 | g5 Nxg5 h6 Nh3 Bxc3+ bxc3 Qxc3+ |
| b5 | quiet (delay) | quiet (delay) | - | 1 | b5 Ng5 Bxc3+ bxc3 Nxe4 |
| a5 | quiet (delay) | quiet (delay) | - | 1 | a5 Nd2 Bxc3 bxc3 Nxe4 |

Label: keep Qxe4+

### 6. `anchor-1373144-47-lead3`

Black to move, ES 0.40. [If Black passes](https://lichess.org/analysis/standard/r3r2k/p3p1bp/2p1Qpp1/2NpP3/3P1P2/1P6/q5PP/3R1RK1_w_-_-_2_22?color=black)

Verdict: threat -> threat. Key now: Qxc6, exf6. Leaves: **exf6**. Joins: **-**. Key after: Qxc6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxc6 | threat | threat | 0.047 | 1 | Qxc6 Rad8 h3 a5 Kh2 fxe5 |
| Rf2 | quiet (delay) | quiet (delay) | 0.030 | 1 | Rf2 Qa3 Rff1 Qb4 Qxc6 a5 Qxd5 |
| Rd3 | quiet | quiet | 0.020 | - | Rd3 Qc2 Rh3 Rg8 Nd3 Raf8 Qxe7 |
| Kh1 | quiet | quiet | 0.016 | - | Kh1 Qe2 Qxc6 fxe5 dxe5 g5 Ne6 |
| exf6 | threat | quiet (delay) | - | 1 | exf6 exf6 Qxc6 Red8 |

Label: ok

### 7. `anchor-820226-25-lead2`

Black to move, ES 0.48. [If Black passes](https://lichess.org/analysis/standard/r2q1rk1/ppp1p1bp/2n1bPp1/3n4/2B5/1P3N1P/PBPN1PP1/R2QK2R_w_KQ_-_1_12?color=black)

Verdict: threat -> threat. Key now: Bxd5, fxg7. Leaves: **Bxd5**. Joins: **-**. Key after: fxg7.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| fxg7 | threat | threat | 0.337 | 3 | fxg7 Rf5 Qe2 Bf7 Bxd5 Qxd5 O-O |
| Qe2 | near (delay) | near (delay) | 0.335 | 2 | Qe2 Qd7 fxg7 Rf5 O-O Nf4 Bxe6+ |
| Bxd5 | threat | near (delay) | 0.319 | 3 | Bxd5 Qxd5 fxg7 Rf4 Qe2 Rd8 Qe3 |
| Ng5 | near (delay) | near (delay) | 0.307 | 2 | Ng5 Bxf6 Bxf6 Rxf6 Nde4 Rf4 O-O |

Label: ok

### 8. `anchor-558396-26-lead1`

White to move, ES 0.53. [If White passes](https://lichess.org/analysis/standard/r1b2rk1/1p1n1ppp/pqn1p3/2ppP3/3P2Q1/2PB4/PPN2PPP/R3K1NR_b_KQ_-_7_13?color=white)

Verdict: threat -> threat. Key now: Qxb2, cxd4. Leaves: **cxd4**. Joins: **-**. Key after: Qxb2.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxb2 | threat | threat | 0.257 | 1 | Qxb2 Kd2 f5 Qh4 c4 Bxf5 Rxf5 |
| f5 | near | near | 0.246 | - | f5 Qd1 Qxb2 Ne2 c4 Rb1 Qxa2 |
| cxd4 | threat | quiet (delay) | 0.149 | 1 | cxd4 cxd4 Qxb2 Qh3 h6 Ne2 Nb4 |
| Ncxe5 | quiet | quiet | 0.105 | - | Ncxe5 dxe5 Qxb2 Ne2 c4 Bxh7+ Kxh7 |
| c4 | quiet (delay) | quiet (delay) | - | 1 | c4 Be2 Qxb2 Kd2 |

Label: ok

### 9. `anchor-2230789-37-lead2`

Black to move, ES 0.70. [If Black passes](https://lichess.org/analysis/standard/r4rk1/pp1b2bp/6p1/q2Ppp2/3pP3/1Q1P2P1/PP2N1BP/2R2RK1_w_-_-_2_18?color=black)

Verdict: threat -> threat. Key now: Qxb7, exf5. Leaves: **exf5**. Joins: **d6+**. Key after: Qxb7, d6+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| d6+ | near (delay) | threat | 0.224 | 1 | d6+ Kh8 exf5 Qd2 f6 Rxf6 Qxb7 |
| exf5 | threat | near (delay) | 0.223 | 1 | exf5 Bxf5 g4 Bxg4 d6+ Kh8 Ng3 |
| Rc7 | near | near | 0.180 | - | Rc7 Qxc7 d6+ Be6 Qxe6+ Qf7 exf5 |
| Qxb7 | threat | threat | 0.164 | 1 | Qxb7 Rfd8 exf5 gxf5 d6 Rab8 Qd5+ |

Label: drop d6+

### 10. `anchor-2557245-50-lead4`

White to move, ES 0.44. [If White passes](https://lichess.org/analysis/standard/3r1rk1/pq3pbp/4p1p1/2nn4/5BN1/2N4Q/PP3PPP/R4RK1_b_-_-_13_22?color=white)

Verdict: threat -> threat. Key now: Bxc3, Nxf4. Leaves: **Bxc3**. Joins: **-**. Key after: Nxf4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxf4 | threat | threat | 0.348 | 4 | Nxf4 Qf3 Qxf3 gxf3 Ncd3 Rfd1 Kh8 |
| Bxc3 | threat | near (delay) | 0.233 | 3 | Bxc3 Bg5 Bg7 Bxd8 Rxd8 Rad1 h5 |
| h5 | near | near | 0.204 | - | h5 Nh6+ Kh7 Nxd5 Rxd5 Ng4 Qb4 |
| f5 | quiet | quiet | 0.110 | - | f5 Nh6+ Kh8 Nxd5 e5 Rad1 Rxd5 |
| Nxc3 | quiet | quiet | - | 1 | Nxc3 bxc3 Rd3 Nh6+ Bxh6 Qxh6 Rxc3 |
| Qxb2 | quiet (smaller) | quiet (smaller) | - | 1 | Qxb2 Nxd5 exd5 Nh6+ Bxh6 Bxh6 |

Label: ok

### 11. `anchor-1609591-48-lead2`

White to move, ES 0.39. [If White passes](https://lichess.org/analysis/standard/r4rk1/ppp4p/3pb3/P3pp2/1P2Pqp1/2NP1P2/1BP1QK2/R4B2_b_-_-_1_23?color=white)

Verdict: threat -> threat. Key now: fxe4, gxf3. Leaves: **fxe4**. Joins: **-**. Key after: gxf3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| fxe4 | threat | quiet (delay) | 0.125 | 1 | fxe4 Qxe4 Qh2+ Ke1 Rxf3 Be2 Raf8 |
| gxf3 | threat | threat | 0.090 | 1 | gxf3 Qxf3 fxe4 Qxf4 Rxf4+ Ke1 exd3 |
| Qh6 | quiet | quiet | 0.065 | - | Qh6 Bg2 Qh4+ Kg1 f4 Kf1 Rf6 |
| Rf7 | quiet | quiet | 0.064 | - | Rf7 Bg2 gxf3 Qxf3 Qd2+ Qe2 Qg5 |
| Qh2+ | quiet (delay) | quiet (delay) | - | 1 | Qh2+ Ke3 Qh6+ Kf2 fxe4 dxe4 gxf3 |

Label: ok

# Second pass, after the owner's labels (2026-12-11)

The labels above: 13 of 16 `ok`, `seed-1281` "drop Bxb8", `anchor-971216-16` "keep Qxe4+",
`anchor-2230789-37-lead2` "drop d6+". Three refinements followed (overlay-review.md, round 4):
the trade rule now asks for a legal recapture (Qxe4+ stays, so its sheet above would list 10 items
today), and two further switches, `parry_any_capture` and `delay_of_a_delay`, whose sheets follow.
With all four switches on, all 16 labels above are met.

## Spot-check: every recorded key that "with: a parry takes away any capture" changes

9 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `seed-435`

White to move, ES 0.40. [If White passes](https://lichess.org/analysis/standard/rr4k1/p2nqppp/2pnp3/2P5/P2P4/2Qb1N2/5PPP/R3R1K1_b_-_-_1_18?color=white)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bf5 | quiet | quiet | 0.239 | - | Bf5 cxd6 Qxd6 a5 Nf6 Ne5 Nd5 |
| Bg6 | quiet | quiet | 0.234 | - | Bg6 cxd6 Qxd6 Nh4 Nf6 Nxg6 hxg6 |
| Ne8 | near | quiet | 0.216 | - | Ne8 Qxd3 Nc7 Reb1 Qd8 a5 h6 |
| Ba6 | quiet | quiet | 0.216 | - | Ba6 cxd6 Qxd6 Ng5 h6 Ne4 Qf8 |

Label: ok

### 2. `seed-849`

Black to move, ES 0.51. [If Black passes](https://lichess.org/analysis/standard/N2q2k1/p2bbr1p/4p1pB/1p1pp3/PPn5/1B1Q1P2/6PP/2R2RK1_w_-_-_1_26?color=black)

Verdict: threat -> none. Key now: axb5. Leaves: **axb5**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| axb5 | threat | quiet | 0.191 | - | axb5 Bxb5 Bxc4 Bxc4 Rxc4 dxc4 Qxd8+ |
| Qe2 | quiet | quiet | 0.108 | - | Qe2 Qxa8 axb5 Nd6 Qxe5 Nf5 Bd2 |
| Qc3 | quiet | quiet | 0.089 | - | Qc3 Bf6 axb5 Bxb5 f4 exf4 Qh3 |
| Rfe1 | quiet | quiet | 0.035 | - | Rfe1 Bxb4 axb5 Bxe1 Rxe1 Qh4 Bd2 |

Label: ok

### 3. `seed-1060`

White to move, ES 0.71. [If White passes](https://lichess.org/analysis/standard/rn2k2r/pp2b1p1/5n1p/8/3p1B2/2Pp2P1/PP1N1P1P/R3KB1R_b_KQkq_-_1_15?color=white)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nc6 | near | quiet | 0.179 | - | Nc6 cxd4 Nd5 Be5 Ndb4 O-O-O Nxe5 |
| dxc3 | near | quiet | 0.165 | - | dxc3 bxc3 Nc6 Bxd3 Nd5 Bg6+ Kd8 |
| g5 | quiet | quiet | 0.135 | - | g5 Be5 Nc6 Bxf6 Bxf6 Ne4 Bg7 |
| O-O | quiet | quiet | 0.088 | - | O-O cxd4 Nc6 Bxd3 Rad8 O-O-O Nxd4 |

Label: ok

### 4. `seed-1281`

Black to move, ES 0.37. [If Black passes](https://lichess.org/analysis/standard/rn1q1rk1/pp3pbp/2p1p3/3p1Np1/3PnB2/2P1P2P/PP1NBPP1/R2QK2R_w_KQ_-_1_12?color=black)

Verdict: threat -> threat. Key now: Bxb8, Nxe4. Leaves: **Bxb8**. Joins: **-**. Key after: Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxg7 | quiet | quiet | 0.228 | - | Nxg7 gxf4 Nh5 fxe3 Nxe4 dxe4 fxe3 |
| Bxb8 | threat | quiet | 0.224 | - | Bxb8 exf5 Bh2 Qe7 O-O f4 Nxe4 |
| Nxe4 | threat | threat | 0.210 | - | Nxe4 gxf4 Nxg7 Kxg7 Nc5 fxe3 O-O |
| Bxg5 | quiet | quiet | 0.057 | - | Bxg5 Qxg5 Nxe4 Qxf5 Ng3 Qg5 Nh5 |

Already labelled on the first sheet (item 4 there). With all four switches on Nxe4 leaves as well and the verdict is none.

Label: drop Nxe4

### 5. `anchor-113319-63`

Black to move, ES 0.73. [If Black passes](https://lichess.org/analysis/standard/8/pR4pk/2P2p1p/1b6/8/5P1P/Pr4P1/6K1_w_-_-_1_33?color=black)

Verdict: threat -> threat. Key now: Rxa7, a4, c7. Leaves: **a4**. Joins: **-**. Key after: Rxa7, c7.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| c7 | threat | threat | 0.242 | 2 | c7 Rc2 Rxb5 Rxc7 Ra5 g5 Ra6 |
| Kh2 | near (delay) | near (delay) | 0.234 | 2 | Kh2 Rxa2 Rxb5 Rc2 Rb7 Rxc6 Rxa7 |
| Rb8 | near | near | 0.234 | - | Rb8 Rxa2 Rxb5 Rc2 Rb7 Rxc6 Rxa7 |
| g4 | near | near | 0.234 | - | g4 Rxa2 Rxb5 Rc2 Ra5 Rc1+ Kg2 |
| a4 | threat | quiet | - | 1 | a4 Rb1+ Kh2 Bd3 Rxa7 |
| Rxa7 | threat | threat | - | - | Rxa7 |

Label: ok

### 6. `anchor-2222567-43`

Black to move, ES 0.75. [If Black passes](https://lichess.org/analysis/standard/1r3rk1/p1p3pp/1q2p3/4Q3/8/6P1/PP2PPKP/R2R4_w_-_-_1_23?color=black)

Verdict: unclear -> none. Key now: -. Leaves: **-**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| f3 | near | quiet | 0.436 | - | f3 Qxb2 Qe4 e5 Rac1 Rb4 Qe3 |
| Rd4 | near | quiet | 0.393 | - | Rd4 Rf5 Qe3 e5 Re4 Qxb2 Qc1 |
| Rf1 | near | quiet | 0.357 | - | Rf1 Qc6+ Kg1 Rf5 Qd4 Qd6 Qxd6 |
| f4 | near | quiet | 0.343 | - | f4 Qc6+ Kg1 Rb5 Rac1 Qb6+ Qd4 |

Label: ok

### 7. `anchor-1245890-53`

Black to move, ES 0.48. [If Black passes](https://lichess.org/analysis/standard/5k2/1p1Q2p1/nq2B1p1/p2pP1Pp/nb1P3P/5P2/1P5B/2N3K1_w_-_-_1_28?color=black)

Verdict: threat -> threat. Key now: Bxd5, Nb3, Ne2, Qc8+, Qf7#, Qxa4, Qxd5. Leaves: **Nb3, Ne2**. Joins: **-**. Key after: Bxd5, Qc8+, Qf7#, Qxa4, Qxd5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qf7# | threat | threat | 0.484 | 0 | Qf7# |
| Qc8+ | threat | threat | 0.484 | 0 | Qc8+ Ke7 Qd7+ Kf8 Qf7# |
| Ne2 | threat | quiet | 0.329 | 1 | Ne2 Qc7 Qxa4 Bd2 Bd7 Nb4 e6 |
| Nd3 | near (delay) | quiet | 0.322 | 1 | Nd3 Qc7 Qxa4 Bd2 Qd7 Qxd7 Bxd7 |
| Nb3 | threat | quiet | - | 1 | Nb3 Be7 Qxa4 Qxe6 Nxa5 |
| Qxd5 | threat | threat | - | - | Qxd5 |
| Qxa4 | threat | threat | - | - | Qxa4 |
| Bxd5 | threat | threat | - | - | Bxd5 |

Label: ok

### 8. `anchor-411320-51-lead1`

Black to move, ES 0.69. [If Black passes](https://lichess.org/analysis/standard/2r1r1k1/p4ppp/1p6/2PpN3/4n3/4P1PP/PP3P2/2R2RK1_w_-_-_1_26?color=black)

Verdict: threat -> none. Key now: cxb6. Leaves: **cxb6**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| cxb6 | threat | quiet | 0.408 | - | cxb6 axb6 Nc6 Kf8 Rfd1 Nf6 Kf1 |
| Nd3 | quiet | quiet | 0.237 | - | Nd3 bxc5 Rfd1 g5 Rc2 Kg7 g4 |
| Nd7 | quiet | quiet | 0.225 | - | Nd7 Nxc5 Nxc5 bxc5 Rfd1 Red8 Rc3 |
| Nf3 | quiet | quiet | 0.210 | - | Nf3 Rxc5 Rfd1 Rd8 Ne5 Rd6 f3 |

Label: ok

### 9. `anchor-120490-50-lead1`

White to move, ES 0.50. [If White passes](https://lichess.org/analysis/standard/3q1rk1/5pp1/7p/2Q5/P1n2P2/B2NP1P1/P1r4P/R2n2K1_b_-_-_1_25?color=white)

Verdict: threat -> threat. Key now: Nxa3, Qxd3. Leaves: **Qxd3**. Joins: **-**. Key after: Nxa3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxd3 | threat | quiet (smaller) | 0.454 | - | Qxd3 Rc1 Nxa3 Rxc2 Nxc2 Qe7 Ndxe3 |
| Nxa3 | threat | threat | 0.406 | 3 | Nxa3 Qd4 Nxe3 Qxe3 Nc4 Qe4 Qb6+ |
| Re8 | near | quiet | 0.400 | - | Re8 Rxd1 Nxe3 Qxc2 Nxc2 Bc5 Qd5 |
| Ndxe3 | quiet (smaller) | quiet (smaller) | 0.301 | - | Ndxe3 Qxf8+ Qxf8 Bxf8 Kxf8 a5 Nxa5 |
| Ncxe3 | quiet (smaller) | quiet (smaller) | - | - | Ncxe3 |

Label: keep Qxd3

## Spot-check: every recorded key that "with: a delay of a delay is a delay" changes

1 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `anchor-2526702-52-lead3`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r6k/pp3r2/7p/2pp4/3Pn1Q1/2q4P/P5P1/R4RK1_b_-_-_1_24?color=white)

Verdict: threat -> threat. Key now: Qe3+, Qxd4+, cxd4. Leaves: **Qe3+**. Joins: **-**. Key after: Qxd4+, cxd4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rg8 | near (delay) | near (delay) | 0.392 | 1 | Rg8 Qe2 Qxd4+ Kh2 Rxf1 Qxf1 Qg7 |
| Qxd4+ | threat | threat | 0.385 | 1 | Qxd4+ Kh2 Qe5+ Kg1 Rg8 Qh4 Rxf1+ |
| Rg7 | quiet | quiet | 0.381 | 1 | Rg7 Qf3 Qxd4+ Kh2 Qe5+ Qf4 Qxf4+ |
| Rxf1+ | near (delay) | near (delay) | 0.368 | 1 | Rxf1+ Rxf1 Qxd4+ Kh2 Qe5+ Kg1 Rg8 |
| cxd4 | threat | threat | - | 1 | cxd4 Rxf7 Qxa1+ Kh2 Qxa2 Rxb7 |
| Raf8 | quiet (delay) | quiet (delay) | - | 1 | Raf8 Qe2 Rxf1+ Rxf1 Rxf1+ Kxf1 cxd4 |
| Qe3+ | threat | quiet (delay) | - | 1 | Qe3+ Kh2 Rxf1 Rxf1 cxd4 |
| c4 | quiet (delay) | quiet (delay) | - | 1 | c4 Rxf7 Qxd4+ Kh2 Qxa1 |

Label: ok

# After the second pass (2026-12-11)

Labels on the second pass: eight `ok`, `seed-1281` "drop Nxe4" (met with all four switches on: verdict
none) and `anchor-120490-50-lead1` "keep Qxd3". For the last one the widened parry test now leaves a
capture that pays on its own square to D-65's first reading, so Qxd3 stays (key Nxa3, Qxd3, as it is
in the registry) and that item would no longer be on the sheet. With all four switches on, all 25
labelled items of this file are met; no other recorded question changes.

All four switches are in the registry since 2026-12-11 (D-73 in the phase's CONTEXT.md).
