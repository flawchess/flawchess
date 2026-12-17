# Threat Check rule candidates, round 6 (2026-12-17)

Two rules from the owner's labels on the round 5 sheet (Phase 282 D-45, D-46). Both are switches on
`GraderRules` and **on in the registry** (rules version 3). A `Label:` line that disagrees with the
proposal turns the rule or the entry back.

- **D-45, the engine's veto.** The material search counts pieces over a few half-moves and the static
  exchange looks at one square, so both can take a blunder for a threat. A key move without an engine
  score is now searched on its own. It is no threat when the opponent is worse off for playing it
  although you passed: by 0.05 expected score or more for a win of the material search, by 0.10 or more
  for a capture that pays on its own square (which you wanted kept even when you have a stronger answer).
- **D-46, a bigger win is no delay.** A move that takes more than the win it delays, and that the engine
  rates higher, is a threat of its own.

## Measurement

Graded from the committed recordings by `scripts/threat_check/measure_rules.py` (1,742 recorded questions,
910 to 916 of them threats).

| | before round 6 | round 6 |
|---|---|---|
| Second sheet R5, keys equal to the owner's (24) | 16 | 17 |
| First sheet, named keys equal to the owner's (7) | 6 | 6 |
| First sheet, verdicts equal to the label (43) | 28 | 28 |
| threat / unclear / none | 916 / 139 / 687 | 910 / 139 / 693 |
| anchors with the game reply in the key (363) | 82 | 82 |
| questions that need an extra engine search | 0 | 101 |

25 keys change: 24 by the veto (27 moves leave, 2 join, 6 questions are left without a threat), 1 by D-46.

**Why the bars are not zero.** Repeated searches of one move differ by up to about 0.03. A bar of zero was
tried first: it took b7, the key you named, out of a won pawn ending at a cost of -0.002, and one of four
equivalent rook moves out of another key. The captures you named as threats on earlier sheets cost
-0.05 at the lowest.

**Known limits.** Smaller threats (one point) are not checked: 77 in 67 of the 1,742 questions have no
engine score. Near a bar the engine's noise decides (entries 2, 22 and 25).

## Every recorded key the round changes

25 of 1,742 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>` for
a move that leaves and is a threat of its own, `drop <move>` for one that joins and is none, and a comment
after `#`. "refuted" in a line's reading is the veto. Seven need your eye: 2, 3, 16, 20, 22, 24 and 25.

### 1. `seed-88`

White to move, ES 0.53. [If White passes](https://lichess.org/analysis/standard/r2q1rk1/1bp1bppp/1p2p3/p1np2P1/2P1n3/1PN1PN2/PBQPBP1P/R3K1R1_b_Q_-_2_12?color=white)

Verdict: threat -> threat. Key now: Bxg5, Nxg5, dxc4. Leaves: **Bxg5**. Joins: **-**. Key after: Nxg5, dxc4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxg5 | threat | threat | 0.128 | 1 | Nxg5 Nxg5 Bxg5 cxd5 exd5 d4 Ne6 |
| Nxc3 | quiet | quiet | 0.118 | - | Nxc3 Qxc3 f6 cxd5 Bxd5 Rc1 Bxf3 |
| f6 | quiet | quiet | 0.114 | - | f6 cxd5 Nxc3 Bxc3 Bxd5 d3 fxg5 |
| a4 | quiet | quiet | 0.094 | - | a4 Nxa4 Nxa4 bxa4 Nc5 cxd5 Bxd5 |
| dxc4 | threat | threat | 0.063 | 1 | dxc4 Nxe4 Bxe4 Qxc4 f6 gxf6 Bxf6 |
| Bxg5 | threat | quiet (refuted) | -0.180 | 1 | Bxg5 Nxe4 dxe4 Nxg5 f6 Nh3 e5 |

Proposed (Claude): ok  # Bxg5 is answered by Nxe4 (-0.180). Your round 5 comment. dxc4 stays; that it is mostly a trade is noted for the next round.

Label: 

### 2. `seed-203`

White to move, ES 0.52. [If White passes](https://lichess.org/analysis/standard/rnbq1rk1/pppp1pb1/6np/6p1/2BPPp1P/2N2N2/PPP3P1/R1BQ1RK1_b_-_-_2_9?color=white)

Verdict: threat -> threat. Key now: Nxh4, gxh4. Leaves: **Nxh4**. Joins: **-**. Key after: gxh4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nc6 | near | near | 0.150 | - | Nc6 hxg5 hxg5 Nd5 b5 Bxb5 Rb8 |
| d5 | quiet | quiet | 0.120 | - | d5 Bxd5 c6 Bb3 Bg4 g3 c5 |
| d6 | quiet | quiet | 0.116 | - | d6 g3 g4 h5 Ne7 Nh4 f3 |
| b5 | quiet | quiet | 0.103 | - | b5 Bxb5 d6 g3 g4 h5 gxf3 |
| gxh4 | threat | threat | -0.081 | 1 | gxh4 Ne2 c6 Nxf4 d5 exd5 cxd5 |
| Nxh4 | threat | quiet (refuted) | -0.146 | - | Nxh4 Nxh4 Nc6 Nf5 d5 Nxd5 Bxf5 |

Proposed (Claude): ok  # Nxh4 is answered by Nxh4 (-0.146). gxh4 also leaves Black worse off (-0.08) but stays above the bar. Worth a look.

Label: drop gxh4 # lichess eval goes from -1.4 to +1.1

### 3. `seed-253`

Black to move, ES 0.74. [If Black passes](https://lichess.org/analysis/standard/3rr1k1/1p3pp1/p3p3/2p1Q1nP/2P4q/1P1PR3/P5B1/3R2K1_w_-_-_2_27?color=black)

Verdict: threat -> none. Key now: Bxb7, Qxc5. Leaves: **Bxb7, Qxc5**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qh2 | quiet | quiet | 0.047 | - | Qh2 Qxh2+ Kxh2 b6 Rg1 Nh7 Bc6 |
| Rf1 | quiet | quiet | 0.034 | - | Rf1 Qxh5 Bxb7 f6 Qc7 f5 Bg2 |
| Rd2 | quiet | quiet | 0.032 | - | Rd2 Qxh5 Bxb7 Rd4 b4 f6 Qxc5 |
| h6 | quiet | quiet | 0.020 | - | h6 Qxh6 Rf1 b6 Rg3 f6 Qc7 |
| Bxb7 | threat | quiet (refuted) | -0.105 | - | Bxb7 Qg4+ Kf2 Qxd1 Qxg5 Qd2+ Kf1 |
| Qxc5 | threat | quiet (refuted) | -0.153 | - | Qxc5 Qxh5 Rg3 Qxd1+ Bf1 Nf3+ Kg2 |

Proposed (Claude): ok  # Bxb7 is answered by Qg4+ (-0.105). Qxc5 is answered by Qxh5 (-0.153). No threat is left. Worth a look.

Label: 

### 4. `seed-378`

Black to move, ES 0.35. [If Black passes](https://lichess.org/analysis/standard/2rr3k/8/pq2p1p1/1p6/3n1Q2/P2B1P1P/1P3RP1/R5K1_w_-_-_1_31?color=black)

Verdict: threat -> threat. Key now: Bxg6, Qf6+, Qh6+. Leaves: **Bxg6**. Joins: **-**. Key after: Qf6+, Qh6+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qh6+ | threat | threat | 0.165 | 1 | Qh6+ Kg8 Qxg6+ Kf8 Qf6+ Kg8 Qg5+ |
| Qf6+ | threat | threat | 0.162 | 1 | Qf6+ Kg8 Qxg6+ Kf8 Re1 Rd7 Qh6+ |
| Qe5+ | quiet (delay) | quiet (delay) | 0.117 | 1 | Qe5+ Kg8 Qg5 Rd7 Re1 Rg7 Qe3 |
| Qf7 | quiet | quiet | 0.055 | - | Qf7 Nf5 Qf6+ Kh7 Bxf5 gxf5 Re1 |
| Bxg6 | threat | quiet (refuted) | -0.579 | - | Bxg6 Ne2+ Kh1 Nxf4 Rff1 Qc5 Bf7 |

Proposed (Claude): ok  # Bxg6 is answered by Ne2+ (-0.579).

Label: 

### 5. `seed-885`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r3k2r/1b1p4/ppn1pqpp/2p5/P1B5/3P1N2/1PP2PPP/R2Q1RK1_b_kq_-_1_14?color=white)

Verdict: threat -> threat. Key now: Qxb2, d5. Leaves: **Qxb2**. Joins: **-**. Key after: d5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| d5 | threat | threat | 0.084 | 1 | d5 Bb3 O-O-O c3 e5 Qe2 Rhe8 |
| Nb4 | quiet | quiet | 0.058 | - | Nb4 Nd2 Qxb2 Rb1 Qf6 Qc1 Qg5 |
| g5 | quiet | quiet | 0.056 | - | g5 c3 d5 Ba2 O-O-O d4 g4 |
| O-O-O | quiet | quiet | 0.034 | - | O-O-O d4 cxd4 Qe2 a5 Rfe1 Rhe8 |
| Qxb2 | threat | quiet (refuted) | -0.106 | - | Qxb2 Rb1 Qf6 Rxb6 Nd8 Nd2 O-O |

Proposed (Claude): ok  # Qxb2 is answered by Rb1 (-0.106).

Label: 

### 6. `seed-1225`

Black to move, ES 0.52. [If Black passes](https://lichess.org/analysis/standard/r1bq1rk1/b1p2ppp/p1n1pn2/1p6/8/1PNP1NP1/P1P2PBP/R1BQ1RK1_w_-_-_2_13?color=black)

Verdict: threat -> none. Key now: Ne5. Leaves: **Ne5**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg5 | quiet | quiet | 0.061 | - | Bg5 h6 Bh4 Ne7 Bxf6 gxf6 Qd2 |
| Qe2 | quiet | quiet | 0.031 | - | Qe2 Rb8 Be3 Bb6 Ne4 Nxe4 dxe4 |
| Qe1 | quiet | quiet | 0.026 | - | Qe1 Rb8 Be3 Bb6 Rd1 Bxe3 Qxe3 |
| Ne5 | threat | quiet (refuted) | -0.147 | 2 | Ne5 Nxe5 Bxa8 Bd4 Ne2 Bxa1 d4 |

Proposed (Claude): ok  # Ne5 is answered by Nxe5 (-0.147). No threat is left; you called this one unclear on the first sheet.

Label: 

### 7. `seed-1304`

White to move, ES 0.38. [If White passes](https://lichess.org/analysis/standard/rn3rk1/1p3ppp/pqp2b2/3p4/4p2P/2P4B/PP4Q1/1K3R1R_b_-_-_2_23?color=white)

Verdict: threat -> threat. Key now: Bxc3, Bxh4. Leaves: **Bxh4**. Joins: **-**. Key after: Bxc3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qd8 | near | near | 0.227 | - | Qd8 Rhg1 Kh8 Bf5 Re8 Qh3 h6 |
| c5 | near | near | 0.219 | - | c5 Rhg1 Rd8 Rf5 Nd7 Qg3 g6 |
| Bxc3 | threat | threat | 0.217 | 1 | Bxc3 Qh2 Bd4 h5 h6 Be6 Kh8 |
| Nd7 | near | near | 0.201 | - | Nd7 Bxd7 Qd8 Bf5 Re8 Bxh7+ Kxh7 |
| Bxh4 | threat | quiet (refuted) | -0.122 | 1 | Bxh4 Bf5 Qd8 Rf4 Bg5 Bxh7+ Kh8 |

Proposed (Claude): ok  # Bxh4 is answered by Bf5 (-0.122).

Label: 

### 8. `seed-1433`

White to move, ES 0.61. [If White passes](https://lichess.org/analysis/standard/r1b2r1k/bpp3pp/p2p1qn1/8/5P2/1BP2QB1/PP1N2PP/R3R2K_b_-_-_8_20?color=white)

Verdict: threat -> none. Key now: Nxf4. Leaves: **Nxf4**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nh4 | quiet | quiet | 0.086 | - | Nh4 Bxh4 Qxh4 g3 Qh6 Re7 c6 |
| Qf5 | quiet | quiet | 0.077 | - | Qf5 Ne4 h6 Ng5 Qg4 Ne6 Bxe6 |
| h6 | quiet | quiet | 0.075 | - | h6 Ne4 Qf5 Ng5 Qg4 Ne6 Bxe6 |
| Rb8 | quiet | quiet | 0.068 | - | Rb8 Ne4 Qf5 Ng5 Bd7 h3 h6 |
| Nxf4 | threat | quiet (refuted) | -0.182 | 1 | Nxf4 Bxf4 Bd7 Be3 Qh4 Qg3 Qxg3 |

Proposed (Claude): ok  # Nxf4 is answered by Bxf4 (-0.182). No threat is left.

Label: 

### 9. `anchor-967123-54`

White to move, ES 0.48. [If White passes](https://lichess.org/analysis/standard/2k5/p1p3B1/8/1p3p2/1P6/2P1b2P/P1r1r1P1/R4R1K_b_-_-_8_28?color=white)

Verdict: threat -> threat. Key now: Rxa2, Rxg2. Leaves: **Rxa2**. Joins: **-**. Key after: Rxg2.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| f4 | quiet (delay) | quiet (delay) | 0.056 | 1 | f4 Be5 Rxg2 Bxf4 Rge2 h4 Bd2 |
| Rxg2 | threat | threat | 0.055 | 1 | Rxg2 Be5 Rg5 a4 bxa4 Rxa4 Kb7 |
| a6 | quiet | quiet | 0.050 | - | a6 Be5 Rxg2 Rxf5 Rge2 Raf1 Rxa2 |
| Kd7 | quiet | quiet | 0.021 | - | Kd7 Rxf5 Rxg2 Be5 Rge2 Bg3 Bc1 |
| Rxa2 | threat | quiet (refuted) | -0.194 | - | Rxa2 Rxa2 Rxa2 h4 c5 Rf3 Bd2 |

Proposed (Claude): ok  # Rxa2 is answered by Rxa2 (-0.194).

Label: 

### 10. `anchor-116514-70`

White to move, ES 0.65. [If White passes](https://lichess.org/analysis/standard/6k1/2pB1p2/6pp/1R1Pp3/4P2B/6PK/2r4P/6b1_b_-_-_3_36?color=white)

Verdict: threat -> threat. Key now: Bxh2, Rxh2+. Leaves: **Bxh2**. Joins: **-**. Key after: Rxh2+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rxh2+ | threat | threat | 0.195 | 1 | Rxh2+ Kg4 h5+ Kf3 Bd4 g4 Rxh4 |
| g5 | quiet (delay) | quiet (delay) | 0.145 | 1 | g5 Bxg5 hxg5 Kg4 Bxh2 Rb3 Kf8 |
| c6 | quiet | quiet | 0.063 | - | c6 dxc6 Rxh2+ Kg4 h5+ Kf3 Rf2+ |
| c5 | quiet | quiet | -0.002 | - | c5 Be7 Rxh2+ Kg4 Bd4 Rb7 h5+ |
| Rf2 | quiet (delay) | quiet (delay) | - | 1 | Rf2 Rb1 Bxh2 Rh1 |
| Re2 | quiet (delay) | quiet (delay) | - | 1 | Re2 Rb1 Bxh2 Rh1 |
| Rd2 | quiet (delay) | quiet (delay) | - | 1 | Rd2 Rb1 Bxh2 Rh1 |
| Ra2 | quiet (delay) | quiet (delay) | - | 1 | Ra2 Rb1 Bxh2 Rh1 |
| h5 | quiet (delay) | quiet (delay) | - | 1 | h5 g4 hxg4+ Kxg4 Bxh2 |
| Kh7 | quiet (delay) | quiet (delay) | - | 1 | Kh7 Rb1 Bxh2 Rh1 |
| Kg7 | quiet (delay) | quiet (delay) | - | 1 | Kg7 Rb1 Bxh2 Rh1 |
| Kf8 | quiet (delay) | quiet (delay) | - | 1 | Kf8 Rb1 Bxh2 Rh1 |
| Bxh2 | threat | quiet (refuted) | -0.346 | - | Bxh2 Bf6 Rb2 Rxb2 Kh7 Rb8 Bxg3 |

Proposed (Claude): ok  # Bxh2 is answered by Bf6 (-0.346). The key you asked for on the second sheet (R5.24).

Label: 

### 11. `anchor-1921811-47`

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/3r2k1/pp4pN/4p1r1/5p2/2q2P2/3p3R/1P1Q2PP/R5K1_w_-_-_1_25?color=black)

Verdict: threat -> threat. Key now: Ng5, Rc1, Rxa7. Leaves: **Rxa7**. Joins: **-**. Key after: Ng5, Rc1.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Ng5 | threat | threat | 0.202 | - | Ng5 e5 fxe5 Qc5+ Kh1 Qc2 Nf3 |
| Rc1 | threat | threat | 0.185 | - | Rc1 Qd4+ Kh1 e5 Ng5 e4 Qa5 |
| Rd1 | quiet | quiet | 0.073 | - | Rd1 e5 Ng5 e4 g4 Qd4+ Kh1 |
| Rf1 | quiet | quiet | 0.025 | - | Rf1 e5 Ng5 Qd4+ Kh1 e4 g4 |
| Rxa7 | threat | quiet (refuted) | -0.346 | - | Rxa7 Qc5+ Kf1 Qxa7 Ng5 Qa4 b3 |

Proposed (Claude): ok  # Rxa7 is answered by Qc5+ (-0.346).

Label: 

### 12. `anchor-1624281-62`

White to move, ES 0.66. [If White passes](https://lichess.org/analysis/standard/4r1k1/1n4pp/1p2p3/p2pP1P1/qP3P1P/P2BQ3/2R5/1K6_b_-_-_1_32?color=white)

Verdict: threat -> threat. Key now: Qxa3, axb4. Leaves: **Qxa3**. Joins: **-**. Key after: axb4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| axb4 | threat | threat | 0.303 | 1 | axb4 Qxb6 Qb3+ Kc1 Qxd3 Qxb7 Qe3+ |
| Ra8 | quiet | quiet | 0.145 | - | Ra8 Qxb6 Qb3+ Kc1 Qxa3+ Kd2 Qxb4+ |
| Rf8 | quiet | quiet | 0.143 | - | Rf8 Ba6 Nd8 Qxb6 axb4 axb4 Qb3+ |
| Qb3+ | quiet | quiet | 0.094 | - | Qb3+ Rb2 Qd1+ Ka2 axb4 Bc2 Qf1 |
| Qxa3 | threat | quiet (refuted) | -0.270 | - | Qxa3 Bxh7+ Kxh7 Qxa3 Nc5 bxc5 bxc5 |

Proposed (Claude): ok  # Qxa3 is answered by Bxh7+ (-0.270).

Label: 

### 13. `anchor-1274415-50`

White to move, ES 0.63. [If White passes](https://lichess.org/analysis/standard/r2qr3/pp4k1/7p/2p1n1bQ/3p2RP/3P2P1/PP3PB1/R5K1_b_-_-_2_26?color=white)

Verdict: threat -> threat. Key now: Nxd3, Nxg4. Leaves: **Nxd3**. Joins: **-**. Key after: Nxg4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxg4 | threat | threat | 0.369 | - | Nxg4 Qxg4 Qc8 Qxc8 Raxc8 hxg5 hxg5 |
| Qd7 | quiet | quiet | 0.278 | - | Qd7 Re4 Bf6 b3 Qf7 Qe2 Nd7 |
| Qe7 | quiet | quiet | 0.274 | - | Qe7 Re4 Bf6 b3 Qf7 Qe2 Kh8 |
| c4 | near | near | 0.168 | - | c4 hxg5 Nxg4 Qxg4 hxg5 dxc4 Qf6 |
| Nxd3 | threat | quiet (refuted) | -0.166 | - | Nxd3 hxg5 Qd6 Be4 Rxe4 gxh6+ Kh8 |

Proposed (Claude): ok  # Nxd3 is answered by hxg5 (-0.166).

Label: 

### 14. `anchor-121294-36-lead1`

White to move, ES 0.44. [If White passes](https://lichess.org/analysis/standard/1k1r1b1r/ppp1q2p/4p3/1Q3pp1/3P4/2N5/PPnB1PPP/3R1RK1_b_-_-_3_18?color=white)

Verdict: threat -> threat. Key now: Nxd4, Rxd4. Leaves: **Rxd4**. Joins: **-**. Key after: Nxd4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxd4 | threat | threat | 0.180 | 1 | Nxd4 Qc4 a6 Rfe1 Bg7 Be3 Nc6 |
| a6 | near | near | 0.159 | - | a6 Qa4 Nxd4 b4 Qxb4 Bxg5 Qxa4 |
| Bg7 | quiet | quiet | 0.090 | - | Bg7 d5 Nd4 Qa4 f4 Rfe1 Rhe8 |
| h6 | quiet | quiet | 0.081 | - | h6 d5 Nd4 Qd3 e5 Be3 Bg7 |
| Rxd4 | threat | quiet (refuted) | -0.261 | - | Rxd4 Bxg5 Qf7 Qa4 Bc5 Qxc2 Rg4 |

Proposed (Claude): ok  # Rxd4 is answered by Bxg5 (-0.261).

Label: 

### 15. `anchor-121294-36-lead2`

White to move, ES 0.48. [If White passes](https://lichess.org/analysis/standard/2kr1b1r/ppp1q2p/4p3/5pp1/3P4/2N5/PPnBQPPP/3R1RK1_b_-_-_1_17?color=white)

Verdict: threat -> threat. Key now: Nxd4, Rxd4. Leaves: **Rxd4**. Joins: **-**. Key after: Nxd4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxd4 | threat | threat | 0.185 | 1 | Nxd4 Qc4 Bg7 Be3 Nc6 Na4 a6 |
| Rg8 | quiet | quiet | 0.084 | - | Rg8 Qc4 Nb4 Ne4 Nd5 Nc5 Qf7 |
| h6 | quiet | quiet | 0.075 | - | h6 Nb5 a6 Bc3 axb5 d5 Bg7 |
| a6 | quiet | quiet | 0.073 | - | a6 d5 e5 Qc4 h6 Qd3 Nd4 |
| Rxd4 | threat | quiet (refuted) | -0.230 | - | Rxd4 Bxg5 Qxg5 Qxe6+ Kd8 Nb5 c5 |

Proposed (Claude): ok  # Rxd4 is answered by Bxg5 (-0.230).

Label: 

### 16. `anchor-121294-36-lead4`

White to move, ES 0.66. [If White passes](https://lichess.org/analysis/standard/2kr1b1r/ppp1q1pp/4p3/5p2/1n1P1B2/2N2Q2/PPP2PPP/3R1RK1_b_-_-_5_15?color=white)

Verdict: threat -> none. Key now: Nxc2. Leaves: **Nxc2**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| g5 | quiet | quiet | 0.094 | - | g5 Be5 Bg7 Bxg7 Qxg7 Na4 Na6 |
| Qd7 | quiet | quiet | 0.086 | - | Qd7 a3 Nd5 Nxd5 exd5 Be5 Rg8 |
| a6 | quiet | quiet | 0.075 | - | a6 a3 Nd5 Nxd5 exd5 Rfe1 Qf7 |
| Rd7 | quiet | quiet | 0.066 | - | Rd7 Na4 Qh4 g3 Qh3 Qb3 Nc6 |
| Nxc2 | threat | quiet (refuted) | -0.112 | 1 | Nxc2 Nb5 c6 Nxa7+ Kd7 a3 Ke8 |

Proposed (Claude): ok  # Nxc2 is answered by Nb5 (-0.112). No threat is left, and Nxc2 is close to the bar. Worth a look.

Label: ok

### 17. `anchor-2533275-36-lead3`

White to move, ES 0.54. [If White passes](https://lichess.org/analysis/standard/rn2k2r/1b1pbpp1/p3p3/1p5p/q3PP1P/3NQNP1/PP4B1/2R1K2R_b_Kkq_-_3_16?color=white)

Verdict: threat -> threat. Key now: Bxe4, Qxa2, Qxe4. Leaves: **Bxe4**. Joins: **-**. Key after: Qxa2, Qxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxe4 | threat | threat | 0.235 | 1 | Qxe4 Qxe4 Bxe4 O-O Nc6 Rfd1 f6 |
| O-O | near (delay) | near (delay) | 0.160 | 1 | O-O Nd2 Nc6 e5 Rac8 O-O Na5 |
| Nc6 | quiet | quiet | 0.133 | - | Nc6 O-O Rc8 f5 O-O Nf4 Na5 |
| Qa5+ | quiet (delay) | quiet (delay) | 0.112 | 1 | Qa5+ Kf2 Bd8 Rhd1 Bb6 Nc5 Qxa2 |
| Bxe4 | threat | quiet (refuted) | -0.154 | 1 | Bxe4 Rc8+ Bd8 b3 Qxa2 Qxe4 Qxg2 |
| Qxa2 | threat | threat | 0.000 | 1 | Qxa2 O-O O-O Kh2 Qa5 e5 Nc6 |
| Bb4+ | quiet (delay) | quiet (delay) | - | 1 | Bb4+ Nxb4 Qxb4+ Kf1 Qxb2 Qd2 |
| f6 | quiet (delay) | quiet (delay) | - | 1 | f6 Rg1 Bxe4 Ra1 |
| Rh7 | quiet (delay) | quiet (delay) | - | 1 | Rh7 Rg1 Bxe4 Rh1 |
| Rg8 | quiet (delay) | quiet (delay) | - | 1 | Rg8 Rg1 Bxe4 Ra1 |
| Bf8 | quiet (delay) | quiet (delay) | - | 1 | Bf8 Rg1 Bxe4 Ra1 |
| Rf8 | quiet (delay) | quiet (delay) | - | 1 | Rf8 Rg1 Bxe4 Ra1 |

Proposed (Claude): ok  # Bxe4 is answered by Rc8+ (-0.154).

Label: 

### 18. `anchor-1626974-47-lead3`

Black to move, ES 0.49. [If Black passes](https://lichess.org/analysis/standard/1r4k1/p4pp1/2n1p2p/8/Q7/3q1N2/PP3PPP/2R3K1_w_-_-_2_22?color=black)

Verdict: threat -> threat. Key now: Qxc6, Rxc6. Leaves: **Rxc6**. Joins: **-**. Key after: Qxc6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxc6 | threat | threat | 0.304 | 2 | Qxc6 Rxb2 Qa8+ Kh7 Qxa7 e5 Qc5 |
| Ne1 | near (delay) | near (delay) | 0.187 | 2 | Ne1 Qd2 Qxc6 Rxb2 Qa8+ Kh7 Qe4+ |
| h3 | quiet | quiet | 0.120 | - | h3 Ne7 Qxa7 Qd6 b3 Nd5 Rc2 |
| h4 | quiet | quiet | 0.095 | - | h4 Nb4 Qxa7 Rf8 b3 Nd5 Qd4 |
| Rxc6 | threat | quiet (refuted) | -0.507 | - | Rxc6 Qb1+ Rc1 Qxc1+ Qd1 Qxd1+ Ne1 |

Proposed (Claude): ok  # Rxc6 is answered by Qb1+ (-0.507).

Label: 

### 19. `anchor-246976-43-lead1`

Black to move, ES 0.68. [If Black passes](https://lichess.org/analysis/standard/2b2r2/1pqn1pkp/3p1np1/1Pp5/6P1/r1B5/P1R1PPBP/Q4RK1_w_-_-_1_22?color=black)

Verdict: threat -> threat. Key now: Bxf6+. Leaves: **-**. Joins: **g5**. Key after: Bxf6+, g5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| g5 | near (delay) | threat | 0.302 | 3 | g5 h6 Bxf6+ Kh7 Bg7 Rg8 Rc3 |
| b6 | near | near | 0.218 | 1 | b6 Qxb6 g5 Kg8 gxf6 Ra6 Qc1 |
| Bb2 | near (delay) | near (delay) | 0.205 | 2 | Bb2 Ra4 g5 h6 Bxf6+ Nxf6 Qxf6+ |
| Bxf6+ | threat | threat | 0.160 | 2 | Bxf6+ Nxf6 g5 Qe7 Rd1 Ra4 h3 |
| Qb2 | quiet (delay) | quiet (delay) | - | 2 | Qb2 Rxc3 Rxc3 Rh8 |
| Rd1 | quiet | quiet | - | 1 | Rd1 h6 Rcd2 Rh8 Bxf6+ Nxf6 Rxd6 |
| Qc1 | quiet | quiet | - | 1 | Qc1 Rxc3 Rxc3 Nxg4 |

Proposed (Claude): ok  # Your round 5 label: g5 is a threat. Bxf6+ stays accepted next to it.

Label: 

### 20. `anchor-237054-39-lead1`

Black to move, ES 0.44. [If Black passes](https://lichess.org/analysis/standard/rn3rk1/5p1p/p1p3pP/1p1p4/1q3B2/2bB1Q2/PP2RPP1/1K1R4_w_-_-_2_20?color=black)

Verdict: threat -> threat. Key now: Bxb8. Leaves: **Bxb8**. Joins: **Rc1**. Key after: Rc1.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bf5 | quiet | quiet | 0.144 | - | Bf5 Bh8 a3 Qc5 Rc1 Qa7 Bd6 |
| a3 | quiet | quiet | 0.128 | - | a3 Qb3 Rc1 b4 Bd6 Nd7 Bf5 |
| Qg3 | quiet | quiet | 0.098 | - | Qg3 c5 Bd6 Nc6 Bxf8 Rxf8 Bxg6 |
| Rc1 | quiet (delay) | threat | 0.087 | 1 | Rc1 Bh8 Bf5 a5 Qg3 Qd4 Bd6 |
| Bxb8 | threat | quiet (refuted) | -0.146 | 1 | Bxb8 Raxb8 Rc1 Bd2 a3 Qf4 Qxf4 |

Proposed (Claude): ok  # Bxb8 is answered by Raxb8 (-0.146). Rc1 was the delay of Bxb8 and moves up. Worth a look.

Label: ok

### 21. `anchor-823189-31-lead3`

Black to move, ES 0.61. [If Black passes](https://lichess.org/analysis/standard/r2q2k1/ppp1brpp/8/4Bb2/2Q5/8/PPP2PPP/RN2K2R_w_KQ_-_1_14?color=black)

Verdict: threat -> none. Key now: Bxc7, Qxc7. Leaves: **Bxc7, Qxc7**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| O-O | quiet | quiet | 0.129 | - | O-O c6 Qc3 Qb6 Na3 Qc5 Nc4 |
| Nc3 | quiet | quiet | 0.107 | - | Nc3 Bxc2 Nd5 Bf8 O-O c6 Nf4 |
| Qb3 | quiet | quiet | 0.084 | - | Qb3 Bf6 Bxf6 Qe8+ Qe3 Rxf6 O-O |
| Bxc7 | threat | quiet (refuted) | -0.219 | 1 | Bxc7 Bb4+ c3 Qxc7 Qxc7 Rxc7 O-O |
| Qxc7 | threat | quiet (refuted) | -0.282 | - | Qxc7 Bb4+ Qc3 Bxc3+ Nxc3 Re7 f4 |

Proposed (Claude): ok  # Bxc7 is answered by Bb4+ (-0.219). Qxc7 is answered by Bb4+ (-0.282). No threat is left.

Label: 

### 22. `anchor-1596259-30-lead2`

White to move, ES 0.72. [If White passes](https://lichess.org/analysis/standard/r1b3k1/p1p1qp1p/2pp2p1/2b1P3/2B5/6Q1/PPP3PP/RN2K2R_b_-_-_1_14?color=white)

Verdict: threat -> threat. Key now: Qxe5+, dxe5. Leaves: **Qxe5+**. Joins: **-**. Key after: dxe5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bd4 | quiet (delay) | quiet (delay) | 0.066 | 1 | Bd4 Nd2 Bxb2 Rb1 Bxe5 Qe3 Bg4 |
| d5 | quiet (delay) | quiet (delay) | 0.061 | 1 | d5 Bd3 Bd4 Nd2 Bxb2 Rb1 Bxe5 |
| Rb8 | quiet | quiet | 0.043 | - | Rb8 Nd2 Bd4 Rf1 d5 Bd3 Rxb2 |
| a5 | quiet | quiet | 0.022 | - | a5 Rf1 d5 Bd3 Bd4 Nd2 Bxe5 |
| dxe5 | threat | threat | -0.078 | 1 | dxe5 Rf1 Be6 Bxe6 Qxe6 Qb3 Qe7 |
| Qxe5+ | threat | quiet (refuted) | -0.115 | 1 | Qxe5+ Qxe5 dxe5 Rf1 Bf5 g4 Bxc2 |
| Bf5 | quiet (delay) | quiet (delay) | - | 1 | Bf5 Rf1 Qxe5+ Qxe5 dxe5 |
| Kg7 | quiet (delay) | quiet (delay) | - | 1 | Kg7 Rf1 f5 Rh1 dxe5 |
| Bd7 | quiet (delay) | quiet (delay) | - | 1 | Bd7 Rf1 Rf8 Rh1 dxe5 |
| Kf8 | quiet (delay) | quiet (delay) | - | 1 | Kf8 Rf1 f5 Rh1 dxe5 |

Proposed (Claude): ok  # Qxe5+ is answered by Qxe5 (-0.115). dxe5 (-0.08) is weak too, but stays above the bar. Worth a look.

Label: ok # Qxe5+ does win a pawn short-term, but at a big (positional?) price later

### 23. `anchor-1103236-24-lead1`

White to move, ES 0.32. [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/ppn2ppp/4p3/2pP4/2P1pN2/2P5/P4PPP/R2QKB1R_b_KQ_-_2_12?color=white)

Verdict: threat -> none. Key now: g5. Leaves: **g5**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| e5 | quiet | quiet | 0.083 | - | e5 Ne2 Ne8 Nc1 e3 Qe2 exf2+ |
| Qd6 | quiet | quiet | 0.043 | - | Qd6 Qd2 e5 Ne2 f5 f3 exf3 |
| b6 | quiet | quiet | 0.033 | - | b6 dxe6 Qf6 Qd2 Bxe6 Be2 Rad8 |
| Qf6 | quiet | quiet | 0.027 | - | Qf6 Qd2 Rd8 Rd1 Ne8 Be2 e5 |
| g5 | threat | quiet (refuted) | -0.084 | 1 | g5 Nh5 exd5 cxd5 Bf5 Be2 Bg6 |

Proposed (Claude): ok  # g5 is answered by Nh5 (-0.084). Your round 5 label: drop g5.

Label: 

### 24. `anchor-1913353-44-lead4`

White to move, ES 0.34. [If White passes](https://lichess.org/analysis/standard/r4rk1/2qn1pbp/1p2p1p1/1PppPb2/P7/4PN2/1B2BPPP/R2Q1RK1_b_-_-_1_19?color=white)

Verdict: threat -> threat. Key now: Bxe5, Nxe5. Leaves: **Bxe5, Nxe5**. Joins: **Bg4**. Key after: Bg4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg4 | quiet (delay) | threat | 0.032 | 1 | Bg4 Ng5 Bxe2 Qxe2 h6 Nf3 Nxe5 |
| Rfd8 | quiet (delay) | quiet (delay) | 0.022 | 1 | Rfd8 Ne1 Nxe5 Ra2 d4 f4 d3 |
| c4 | quiet (delay) | quiet (delay) | 0.010 | 1 | c4 Bc3 Rfc8 Ra2 Nxe5 Nd4 Bd3 |
| h5 | quiet (delay) | quiet (delay) | 0.009 | 1 | h5 Ra2 Bg4 Ng5 Bxe2 Qxe2 Bxe5 |
| Bxe5 | threat | quiet (refuted) | -0.368 | 1 | Bxe5 Nxe5 Nxe5 g4 Be4 f3 f5 |
| Nxe5 | threat | quiet (refuted) | -0.166 | 1 | Nxe5 Nxe5 Bxe5 Bxe5 Qxe5 g4 Be4 |
| Be4 | quiet (delay) | quiet (refuted) | -0.055 | 1 | Be4 Ng5 Bxe5 Bxe5 Qxe5 f4 Qc7 |
| h6 | quiet (delay) | quiet (delay) | - | 1 | h6 Kh1 Bxe5 Bxe5 Nxe5 |
| Ra7 | quiet (delay) | quiet (delay) | - | 1 | Ra7 Kh1 Bxe5 Bxe5 Nxe5 |
| Bh8 | quiet (delay) | quiet (delay) | - | 1 | Bh8 Kh1 Nxe5 Bxe5 Bxe5 |
| Kh8 | quiet (delay) | quiet (delay) | - | 1 | Kh8 Kh1 Bxe5 Bxe5+ Nxe5 |
| Rfe8 | quiet (delay) | quiet (delay) | - | 1 | Rfe8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rae8 | quiet (delay) | quiet (delay) | - | 1 | Rae8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rad8 | quiet (delay) | quiet (delay) | - | 1 | Rad8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rfc8 | quiet (delay) | quiet (delay) | - | 1 | Rfc8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rac8 | quiet (delay) | quiet (delay) | - | 1 | Rac8 Kh1 Bxe5 Bxe5 Nxe5 |
| Qb8 | quiet (delay) | quiet (delay) | - | 1 | Qb8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rfb8 | quiet (delay) | quiet (delay) | - | 1 | Rfb8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rab8 | quiet (delay) | quiet (delay) | - | 1 | Rab8 Kh1 Bxe5 Bxe5 Nxe5 |

Proposed (Claude): ok  # Bxe5 is answered by Nxe5 (-0.368). Nxe5 is answered by Nxe5 (-0.166). Bg4 was the delay of the captures and moves up; a weak key (0.03). Worth a look.

Label: ok

### 25. `anchor-1913353-44-lead5`

White to move, ES 0.35. [If White passes](https://lichess.org/analysis/standard/r4rk1/1pqn1pbp/4p1p1/1PppPb2/8/P3PN2/1B2BPPP/R2Q1RK1_b_-_-_1_18?color=white)

Verdict: threat -> threat. Key now: Bxe5, Nxe5. Leaves: **Bxe5**. Joins: **-**. Key after: Nxe5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg4 | quiet (delay) | quiet (delay) | 0.044 | 1 | Bg4 a4 c4 Ra2 Rfd8 Qa1 Bxf3 |
| c4 | quiet (delay) | quiet (delay) | 0.044 | 1 | c4 a4 Bg4 Ba3 Bxf3 Bxf3 Nxe5 |
| Rfc8 | quiet (delay) | quiet (delay) | 0.040 | 1 | Rfc8 a4 c4 Bc3 Nxe5 Nd4 Bd3 |
| Rfd8 | quiet (delay) | quiet (delay) | 0.033 | 1 | Rfd8 Nh4 Bxe5 Bxe5 Nxe5 Nxf5 exf5 |
| Bxe5 | threat | quiet (refuted) | -0.299 | 1 | Bxe5 Nxe5 Nxe5 g4 Be4 f3 Bxf3 |
| Nxe5 | threat | threat | -0.095 | 1 | Nxe5 Bxe5 Bxe5 Nxe5 Qxe5 g4 Be4 |
| Be4 | quiet (delay) | quiet (delay) | - | 1 | Be4 Kh1 Bxf3 gxf3 Bxe5 |
| h5 | quiet (delay) | quiet (delay) | - | 1 | h5 Kh1 Bxe5 Bxe5 Nxe5 |
| h6 | quiet (delay) | quiet (delay) | - | 1 | h6 Kh1 Bxe5 Bxe5 Nxe5 |
| b6 | quiet (delay) | quiet (delay) | - | 1 | b6 Kh1 Bxe5 Bxe5 Nxe5 |
| Ra7 | quiet (delay) | quiet (delay) | - | 1 | Ra7 Kh1 Bxe5 Bxe5 Nxe5 |
| Bh8 | quiet (delay) | quiet (delay) | - | 1 | Bh8 Kh1 Nxe5 Bxe5 Bxe5 |
| Kh8 | quiet (delay) | quiet (delay) | - | 1 | Kh8 Kh1 Bxe5 Bxe5+ Nxe5 |
| Rfe8 | quiet (delay) | quiet (delay) | - | 1 | Rfe8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rae8 | quiet (delay) | quiet (delay) | - | 1 | Rae8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rad8 | quiet (delay) | quiet (delay) | - | 1 | Rad8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rac8 | quiet (delay) | quiet (delay) | - | 1 | Rac8 Kh1 Bxe5 Bxe5 Nxe5 |
| Qb8 | quiet (delay) | quiet (delay) | - | 1 | Qb8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rfb8 | quiet (delay) | quiet (delay) | - | 1 | Rfb8 Kh1 Bxe5 Bxe5 Nxe5 |
| Rab8 | quiet (delay) | quiet (delay) | - | 1 | Rab8 Kh1 Bxe5 Bxe5 Nxe5 |

Proposed (Claude): ok  # Bxe5 is answered by Nxe5 (-0.299). The same game one move earlier: Nxe5 stays by a hair. Worth a look.

Label: ok

## Smaller threats that go (D-47, no label needed)

Worth one point before, none now. The accepted arrows of these questions do not change.

| Question | Move and answer | Cost to the opponent |
|---|---|---|
| `seed-108` | Nxd4 Nxd4 | 0.328 |
| `seed-260` | Nxc5 Bxe5 | 0.187 |
| `seed-1077` | Rxf6 Qxg7# | 0.368 |
| `seed-1283` | Bxh2 Nxd7 | 0.128 |
| `anchor-419540-64` | Qxh3 bxc3 | 0.232 |
| `anchor-1245890-53` | Qxa4 Qxd4+ | 0.252 |
| `anchor-2556734-52` | Nxa2 Rg1 | 0.197 |
| `anchor-1934181-28-lead1` | Nxe5 Nxe5+ | 0.341 |
| `anchor-2758589-88-lead3` | Qxh3 d7 | 0.172 |
| `anchor-1594561-22-lead2` | Qxe2 Re1 | 0.151 |

## Follow-up: one bar of 0.06, read with deeper searches (D-48)

From your label on entry 2. These 12 questions have another key than the sheet above shows (or than
before round 6, when they are not on it). In brackets: what the move costs, negative when it helps the player.
A label is only needed where you disagree.

| If the player passes | Leaves | Joins | Key now |
|---|---|---|---|
| [`seed-79`](https://lichess.org/analysis/standard/r1b1k1nr/p1p4p/1bp1qp2/8/1P2p3/2P2NB1/P4PPP/RN1Q1RK1_b_kq_-_1_14?color=white) | exf3 (-0.061) | - | none, unclear |
| [`seed-116`](https://lichess.org/analysis/standard/r2r2k1/1b2qp1p/npp2bp1/1P2p3/p1PpP3/N2P1BR1/PBQ2P1P/1K4R1_w_-_-_1_24?color=black) | Qxa4 (-0.085) | - | bxa6 |
| [`seed-203`](https://lichess.org/analysis/standard/rnbq1rk1/pppp1pb1/6np/6p1/2BPPp1P/2N2N2/PPP3P1/R1BQ1RK1_b_-_-_2_9?color=white) | gxh4 (-0.092) | - | none, unclear |
| [`anchor-1111828-37`](https://lichess.org/analysis/standard/2kr2r1/ppp2p1p/4b3/q7/1b2QP2/1P1P1BP1/PBP4P/R2K3R_w_-_-_5_20?color=black) | Qxh7 (-0.140) | - | Qxb7+ |
| [`anchor-1245807-64`](https://lichess.org/analysis/standard/2kr2r1/pp6/4p3/2B1Q3/2q2P1p/3p2nP/P2P1RPK/1R6_b_-_-_1_33?color=white) | Qxa2 (-0.107) | - | none, none |
| [`anchor-1630305-25-lead5`](https://lichess.org/analysis/standard/r1bqkb1r/ppp2pp1/2n2n1p/4p3/3PP3/2P2N2/P4PPP/RNBQKB1R_w_KQkq_-_1_9?color=black) | dxe5 (-0.091), Nxe5 (-0.099) | - | none, none |
| [`anchor-2230789-37-lead3`](https://lichess.org/analysis/standard/r4rk1/pp1b2bp/3p2p1/q2PPp2/3pP3/3P2P1/PP2N1BP/2RQ1RK1_w_-_-_1_17?color=black) | Nxd4 (-0.080) | - | exd6 |
| [`anchor-1889363-67-lead1`](https://lichess.org/analysis/standard/8/1pp3p1/3p1pkp/p2P4/P1Pp1PPP/1Pb1rN2/5K2/3R4_w_-_-_5_34?color=black) | Nxd4 (-0.067) | - | h5+ |
| [`anchor-2557245-50-lead2`](https://lichess.org/analysis/standard/5rk1/p4pbp/4p1p1/2nr4/5BN1/6Q1/Pq3PPP/R4RK1_b_-_-_1_24?color=white) | Qxa1 (-0.066) | Rd3 | Rd3 |
| [`anchor-2557245-50-lead3`](https://lichess.org/analysis/standard/5rk1/pq3pbp/4p1p1/2nr4/5BN1/7Q/PP3PPP/R4RK1_b_-_-_1_23?color=white) | Bxb2 (-0.090) | - | Qxb2 |
| [`anchor-1913353-44-lead4`](https://lichess.org/analysis/standard/r4rk1/2qn1pbp/1p2p1p1/1PppPb2/P7/4PN2/1B2BPPP/R2Q1RK1_b_-_-_1_19?color=white) | - | Be4 | Bg4, Be4 |
| [`anchor-1913353-44-lead5`](https://lichess.org/analysis/standard/r4rk1/1pqn1pbp/4p1p1/1PppPb2/8/P3PN2/1B2BPPP/R2Q1RK1_b_-_-_1_18?color=white) | Nxe5 (-0.124) | Bg4, Be4 | Bg4, Be4 |
