# Threat Check: material-search spot-check (2026-12-05)

Positions where the material-only search (forced net material win or mate within the opponent's
move plus 3 plies, captures played out) and the current grader disagree. Random draw per group,
seed 273. Lines are in SAN from the position after the player passes. 'Best defence found' is the
search's own line: the defence that keeps the most material. Both lichess links open the board
from the player's side.

**How to label:** type on each `Label:` line, one verdict for the position (not per move):

- `t Nxf2` : a threat, with the move that carries it (several: `t Nxf2 Qh4`)
- `n` : no threat, passing is fine
- `u` : unclear, neither answer should be marked wrong (the drill would not ask this question)

Anything after `#` is a free note, e.g. `u # wins a pawn but the position is already lost`.

| group | disagreements | drawn |
|---|---|---|
| A1 Dropped: a capture the current grader calls a threat (clean pawn tier) | 23 | 5 |
| A2 Dropped: material read off the engine line, the line does not stand out | 46 | 7 |
| A3 Dropped: the engine line stands out by 0.15, no forced material in 4 plies | 28 | 8 |
| B1 New: the threat move is outside the engine's top four | 46 | 6 |
| B2 New: in the top four, costs under 0.05 ES | 63 | 6 |
| B3 New: in the top four, costs 0.05 to 0.15 ES | 36 | 4 |
| B4 New: in the top four, costs 0.15 or more (current: near) | 25 | 4 |
| B5 New: the engine scores the move as good for the player | 3 | 3 |

## A1. Dropped: a capture the current grader calls a threat (clean pawn tier)

### 1. `seed-1030`

Black to move, ES 0.84. [Position](https://lichess.org/analysis/standard/r3k1nr/3b2pp/2qb1p2/p3p3/2p1PP2/2Pp1NB1/PP1Q2PP/2KR3R_b_kq_-_2_20?color=black) · [If Black passes](https://lichess.org/analysis/standard/r3k1nr/3b2pp/2qb1p2/p3p3/2p1PP2/2Pp1NB1/PP1Q2PP/2KR3R_w_kq_-_3_21?color=black)

**Current grader: threat**, key: fxe5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 21. fxe5 Be7 22. Kb1 Qa6 23. Rhf1 fxe5 | 0.063 | 1 | threat |
| 21. Rhe1 Ne7 22. fxe5 fxe5 23. Bxe5 O-O | 0.016 | 1 | near |
| 21. Rde1 Ne7 22. fxe5 fxe5 23. Bxe5 O-O | 0.011 | 1 | near |
| 21. Rhf1 exf4 22. Bxf4 Bxf4 23. Qxf4 Ne7 | 0.010 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # Qxe4 wins back the pawn, but it's a huge blunder and reverses the eval. So white's material gain of a pawn stands.

### 2. `anchor-404486-44-lead4`

White to move, ES 0.86. [Position](https://lichess.org/analysis/standard/r2q1k1r/1bp2pp1/pp5p/3P4/2B2Q2/8/PPP2PPP/4RRK1_w_-_-_5_19?color=white) · [If White passes](https://lichess.org/analysis/standard/r2q1k1r/1bp2pp1/pp5p/3P4/2B2Q2/8/PPP2PPP/4RRK1_b_-_-_6_19?color=white)

**Current grader: threat**, key: Bxd5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 19...b5 20. Bb3 Bxd5 21. Rd1 c6 22. Bxd5 | 0.161 | 1 | near |
| 19...Qd6 20. Re5 Re8 21. Rxe8+ Kxe8 22. Re1+ | 0.154 | 0 | near |
| 19...Bxd5 20. Rd1 c6 21. Bxd5 cxd5 22. Qf3 | 0.149 | 1 | threat |
| 19...g5 20. Qd4 Rg8 21. Bb3 Qd6 22. c4 | 0.124 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # 19...Bxd5 20. Rd1 c6 21. Bxd5 cxd5 does win a pawn

### 3. `anchor-1894221-42-lead1`

White to move, ES 0.35. [Position](https://lichess.org/analysis/standard/3qk2r/4n1p1/2p1ppb1/r1np2Pp/5P1P/P1Q1P3/4N1B1/RN2K2R_w_KQk_-_4_21?color=white) · [If White passes](https://lichess.org/analysis/standard/3qk2r/4n1p1/2p1ppb1/r1np2Pp/5P1P/P1Q1P3/4N1B1/RN2K2R_b_KQk_-_5_21?color=white)

**Current grader: threat**, key: fxg5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 21...Nd3+ 22. Kf1 O-O 23. Nd2 Rc5 24. Qb3 | 0.138 | 0 | quiet |
| 21...fxg5 22. O-O Bd3 23. fxg5 Bxe2 24. Rf2 | 0.103 | 3 | threat |
| 21...Na4 22. Qd2 Nc5 23. O-O Nb3 24. Qc3 | 0.094 | 0 | near |
| 21...Qb6 22. O-O Na4 23. Qd2 Nb2 24. gxf6 | 0.060 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n

### 4. `anchor-1103236-24-lead4`

White to move, ES 0.34. [Position](https://lichess.org/analysis/standard/r1bqk2r/pp3ppp/n3pb2/2pP4/2P1p3/2N5/PP3PPP/R2QKBNR_w_KQkq_-_0_9?color=white) · [If White passes](https://lichess.org/analysis/standard/r1bqk2r/pp3ppp/n3pb2/2pP4/2P1p3/2N5/PP3PPP/R2QKBNR_b_KQkq_-_1_9?color=white)

**Current grader: threat**, key: exd5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 9...O-O 10. Nge2 Nb4 11. Nf4 Be5 12. g3 | 0.106 | 0 | quiet |
| 9...Qb6 10. Qd2 O-O 11. Nge2 Nb4 12. Ng3 | 0.054 | 0 | quiet |
| 9...exd5 10. cxd5 Nb4 11. a3 Bxc3+ 12. bxc3 | 0.053 | 1 | threat |
| 9...Bxc3+ 10. bxc3 O-O 11. Ne2 Nc7 12. dxe6 | 0.049 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n

### 5. `seed-1343`

Black to move, ES 0.56. [Position](https://lichess.org/analysis/standard/5rnk/1q2pp1p/3p2p1/p2PP1N1/3P4/1Pp3PP/2Q2P2/5RK1_b_-_-_3_31?color=black) · [If Black passes](https://lichess.org/analysis/standard/5rnk/1q2pp1p/3p2p1/p2PP1N1/3P4/1Pp3PP/2Q2P2/5RK1_w_-_-_4_32?color=black)

**Current grader: threat**, key: Qxc3

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 32. Qxc3 h6 33. Nf3 Rc8 34. Qxa5 Qxb3 | 0.074 | 1 | threat |
| 32. Re1 Qxd5 33. Qxc3 Kg7 34. h4 Rb8 | 0.063 | 0 | quiet |
| 32. exd6 Qxd5 33. h4 h6 34. Ne4 exd6 | 0.044 | 0 | quiet |
| 32. h4 h6 33. Ne4 Qxd5 34. exd6 Rc8 | 0.039 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: u # It's a threat of white taking a pawn with Qxc3 which is masked by black winning a different pawn (Qxd5). It's quite complicated since the engine's way to protect the pawn with Rc8 drops a different pawn which the rook protected (Nxf7) 

## A2. Dropped: material read off the engine line, the line does not stand out

### 6. `anchor-820226-25`

Black to move, ES 0.47. [Position](https://lichess.org/analysis/standard/r2q2k1/ppp1p2p/2n1brp1/3n4/2B5/1P3N1P/P1PN1PP1/R2Q1RK1_b_-_-_1_13?color=black) · [If Black passes](https://lichess.org/analysis/standard/r2q2k1/ppp1p2p/2n1brp1/3n4/2B5/1P3N1P/P1PN1PP1/R2Q1RK1_w_-_-_2_14?color=black)

**Current grader: threat**, key: Ng5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 14. Ne4 Rf5 15. Nfg5 Bc8 16. g4 Rxg5 | 0.281 | 0 | near |
| 14. Ng5 Kg7 15. Nde4 Bg8 16. Bxd5 Bxd5 | 0.253 | 2 | threat |
| 14. Re1 Bf5 15. Ne4 Bxe4 16. Rxe4 Rd6 | 0.204 | 0 | near |
| 14. Qe1 Nf4 15. Ne4 Rf5 16. Bxe6+ Nxe6 | 0.115 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n # complicated engine stuff, I don't see an obvious threat

### 7. `anchor-237054-39-lead4`

Black to move, ES 0.53. [Position](https://lichess.org/analysis/standard/rn1q1rk1/5p1p/p1p3pP/1p1p4/3b1B2/3B1Q2/PPP2PP1/2KRR3_b_-_-_1_16?color=black) · [If Black passes](https://lichess.org/analysis/standard/rn1q1rk1/5p1p/p1p3pP/1p1p4/3b1B2/3B1Q2/PPP2PP1/2KRR3_w_-_-_2_17?color=black)

**Current grader: threat**, key: Bxg6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 17. Bxg6 fxg6 18. Rxd4 Qf6 19. Qe3 c5 | 0.150 | 1 | threat |
| 17. Qg3 Qf6 18. c3 Bc5 19. Re2 Nd7 | 0.100 | 0 | quiet |
| 17. Bf5 Bf6 18. Bh3 a5 19. a3 Na6 | 0.076 | 0 | quiet |
| 17. Re2 Nd7 18. Qg3 Bf6 19. Bc7 Bg5+ | 0.058 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # Bxg6 sacrifices a bishop for a pawn with a discovered attack from the rook on d1 against the bishop on d4. So the sacrificed bishop is won right back, netting a material gain of one pawn.

### 8. `anchor-420356-74-lead4`

White to move, ES 0.41. [Position](https://lichess.org/analysis/standard/4k1r1/1r1q1p2/3bnP1p/1p6/3p4/1Q4B1/2B3PP/1N3RK1_w_-_-_3_34?color=white) · [If White passes](https://lichess.org/analysis/standard/4k1r1/1r1q1p2/3bnP1p/1p6/3p4/1Q4B1/2B3PP/1N3RK1_b_-_-_4_34?color=white)

**Current grader: threat**, key: Bxg3, d3

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 34...Bxg3 35. Bf5 Be5 36. Nd2 Bxf6 37. Ra1 | 0.171 | 4 | threat |
| 34...d3 35. Bxd6 Qc6 36. Rf2 dxc2 37. Rxc2 | 0.151 | 2 | threat |
| 34...Rg5 35. Nd2 Bxg3 36. hxg3 d3 37. Bxd3 | 0.119 | 0 | quiet |
| 34...Rb6 35. Nd2 Bxg3 36. hxg3 d3 37. Bxd3 | 0.102 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: u # the threats Bxg3 and d3 are real but the material gain of one pawn comes only at deeper plies

### 9. `anchor-1605898-32`

White to move, ES 0.19. [Position](https://lichess.org/analysis/standard/r3k2r/pNpn1ppp/Qbp5/8/4p3/P6P/1PPPNqPK/R1B5_w_kq_-_2_17?color=white) · [If White passes](https://lichess.org/analysis/standard/r3k2r/pNpn1ppp/Qbp5/8/4p3/P6P/1PPPNqPK/R1B5_b_kq_-_3_17?color=white)

**Current grader: threat**, key: Ne5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 17...Ne5 18. Qxb6 axb6 19. Kh1 Qxe2 20. b4 | 0.167 | 9 | threat |
| 17...O-O 18. b4 Ne5 19. Bb2 Nf3+ 20. Kh1 | 0.045 | 0 | quiet |
| 17...Nf6 18. d4 exd3 19. Qxd3 O-O 20. Bd2 | 0.037 | 0 | quiet |
| 17...e3 18. dxe3 O-O 19. Bd2 Rfe8 20. b4 | 0.024 | -1 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: u # The position is already mpletely lost for white. Ne5 forces white to sacrifice a queen for a bishop with Qxb6, but anything wins for black.

### 10. `seed-947`

Black to move, ES 0.68. [Position](https://lichess.org/analysis/standard/r2qkb1r/pppnpppb/n6p/3P4/1PP1P3/P1NB1N2/5PPP/R2QK2R_b_KQkq_-_2_12?color=black) · [If Black passes](https://lichess.org/analysis/standard/r2qkb1r/pppnpppb/n6p/3P4/1PP1P3/P1NB1N2/5PPP/R2QK2R_w_KQkq_-_3_13?color=black)

**Current grader: threat**, key: c5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 13. e5 g6 14. e6 fxe6 15. Qc2 Bg7 | 0.216 | -1 | near |
| 13. c5 Naxc5 14. bxc5 c6 15. O-O Nxc5 | 0.187 | 2 | threat |
| 13. O-O g5 14. e5 Bxd3 15. Qxd3 g4 | 0.150 | 0 | near |
| 13. Qc2 e6 14. e5 Bxd3 15. Qxd3 Qe7 | 0.105 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n # c5 is not a material threat. It squeezes blacks position to a degree where the engine sacrifices a knight for a pawn with Naxc5 for some counterplay, instead of further retreat.

### 11. `anchor-815795-81`

Black to move, ES 0.49. [Position](https://lichess.org/analysis/standard/6k1/5p2/b3p3/1N4p1/1PB1R1Pp/P6P/2r2PK1/8_b_-_-_2_41?color=black) · [If Black passes](https://lichess.org/analysis/standard/6k1/5p2/b3p3/1N4p1/1PB1R1Pp/P6P/2r2PK1/8_w_-_-_3_42?color=black)

**Current grader: threat**, key: Bxe6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 42. Nd6 Bxc4 43. Rxc4 Rd2 44. Ne4 Ra2 | 0.373 | 0 | near |
| 42. Bd3 Rd2 43. Re3 f5 44. Be2 Kf7 | 0.285 | 0 | near |
| 42. Bxe6 Bb7 43. Bf5 Kg7 44. Nd6 Bd5 | 0.281 | 1 | threat |
| 42. Bb3 Rc1 43. Nd6 Bf1+ 44. Kh2 Bd3 | 0.247 | 0 | near |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n # White breaks through with a sacrifice of a bishop for a pawn with Bxe6. But it's not the best move.

### 12. `seed-571`

White to move, ES 0.63. [Position](https://lichess.org/analysis/standard/r3k1nr/1pq2ppp/p2bp3/2ppn3/5B2/2NP2P1/PPP1QPBP/R4RK1_w_kq_-_0_12?color=white) · [If White passes](https://lichess.org/analysis/standard/r3k1nr/1pq2ppp/p2bp3/2ppn3/5B2/2NP2P1/PPP1QPBP/R4RK1_b_kq_-_1_12?color=white)

**Current grader: threat**, key: Nf6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 12...Ne7 13. Nb1 N5c6 14. Bxd6 Qxd6 15. c3 | 0.268 | 0 | near |
| 12...Kf8 13. Na4 Nd7 14. Bxd6+ Qxd6 15. c4 | 0.234 | 0 | near |
| 12...Nf6 13. Bxe5 Bxe5 14. Nxd5 Nxd5 15. Bxd5 | 0.165 | 2 | threat |
| 12...O-O-O 13. Na4 Nc6 14. Bxd6 Qxd6 15. Qe3 | 0.145 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: n # clearly a false alarm. the material difference in favour of black is not forced, but a tactical sacrifice by white who wins the material back a few plies down the line.

## A3. Dropped: the engine line stands out by 0.15, no forced material in 4 plies

### 13. `anchor-1246791-81`

Black to move, ES 0.48. [Position](https://lichess.org/analysis/standard/8/R4p2/1pk1bP1p/4P3/2P4r/3BK3/8/8_b_-_-_9_41?color=black) · [If Black passes](https://lichess.org/analysis/standard/8/R4p2/1pk1bP1p/4P3/2P4r/3BK3/8/8_w_-_-_10_42?color=black)

**Current grader: threat**, key: Re7

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 42. Re7 Kc5 43. Rxe6 Rh3+ 44. Kf4 Rxd3 | 0.308 | 3 | threat |
| 42. Be4+ Kc5 43. Rc7+ Kb4 44. Rc6 Bg4 | 0.271 | 0 | near |
| 42. Be2 Rh3+ 43. Bf3+ Kc5 44. Rc7+ Kb4 | 0.093 | 0 | quiet |
| 42. Bf1 Kc5 43. Rc7+ Kb4 44. Rc6 Rh5 | 0.012 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # This one is hard to see. Re7 forces black to sacrifice a bishop for a pawn or a rook for a bishop, just to hang on a bit longer.

### 14. `seed-1309`

Black to move, ES 0.54. [Position](https://lichess.org/analysis/standard/1rbq1rk1/4bppp/p2ppn2/1Pp5/2PnPN2/1PN3P1/1B1P1PBP/R2Q1RK1_b_-_-_0_12?color=black) · [If Black passes](https://lichess.org/analysis/standard/1rbq1rk1/4bppp/p2ppn2/1Pp5/2PnPN2/1PN3P1/1B1P1PBP/R2Q1RK1_w_-_-_1_13?color=black)

**Current grader: threat**, key: bxa6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 13. bxa6 Bd7 14. Nd3 Qc7 15. Ne2 Nc6 | 0.240 | 1 | threat |
| 13. Nfe2 axb5 14. Nxd4 cxd4 15. Nxb5 e5 | 0.124 | 0 | quiet |
| 13. e5 dxe5 14. bxa6 exf4 15. a7 Bb7 | 0.107 | -3 | quiet |
| 13. Nce2 Nxe2+ 14. Qxe2 axb5 15. e5 dxe5 | 0.082 | -1 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # bxa6 looks like a clean pawn win to me, even though it might be hard to protect the passer on a6 down the line.

### 15. `anchor-1915286-21-lead1`

Black to move, ES 0.50. [Position](https://lichess.org/analysis/standard/r3k2r/ppp1ppbp/2n3p1/4Pb2/4n3/3BBN2/PPP2PPP/R2N1RK1_b_kq_-_4_10?color=black) · [If Black passes](https://lichess.org/analysis/standard/r3k2r/ppp1ppbp/2n3p1/4Pb2/4n3/3BBN2/PPP2PPP/R2N1RK1_w_kq_-_5_11?color=black)

**Current grader: threat**, key: g4

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 11. g4 Nd2 12. Nxd2 Bxd3 13. cxd3 Nxe5 | 0.235 | 2 | threat |
| 11. Bb5 O-O-O | 0.068 | - | quiet |
| 11. Re1 h5 12. Bb5 Bd7 13. Bxa7 Nxe5 | 0.039 | 0 | quiet |
| 11. h3 h6 12. Nh4 h5 13. f4 Ng3 | 0.024 | 0 | quiet |

**Material search: unclear**

| move | forced gain | best defence found |
|---|---|---|
| g4 | 1 | 11. g4 Bxe5 12. gxf5 gxf5 |

Label: t # g4 attacks the bishop on f5 which defends the knight on e4. The knight is lost either way which is a real material gain for white.

### 16. `seed-618`

White to move, ES 0.42. [Position](https://lichess.org/analysis/standard/rn2k1n1/ppp2pp1/3p2q1/2b1p3/2B1P3/3P2Br/PPP2P1P/RN1Q1RK1_w_q_-_0_11?color=white) · [If White passes](https://lichess.org/analysis/standard/rn2k1n1/ppp2pp1/3p2q1/2b1p3/2B1P3/3P2Br/PPP2P1P/RN1Q1RK1_b_q_-_1_11?color=white)

**Current grader: threat**, key: Rxg3+

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 11...Rxg3+ 12. Kh1 Rh3 13. Rg1 Qh6 14. Rg2 | 0.277 | 3 | threat |
| 11...d5 12. Bb5+ c6 13. Kg2 Rh6 14. Ba4 | 0.118 | 0 | near |
| 11...Nc6 12. Kg2 Rh5 13. Nd2 O-O-O 14. c3 | 0.063 | 0 | quiet |
| 11...Ne7 12. Kg2 Rh6 13. Nd2 Nbc6 14. c3 | 0.057 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # Rxg3+ is by far the strongest move and the rook cannot be reasonably recaptured.

### 17. `anchor-420356-74`

White to move, ES 0.69. [Position](https://lichess.org/analysis/standard/4k1r1/1r3p2/4nq1p/1p3B2/8/1Q1p2P1/3N2PK/5R2_w_-_-_0_38?color=white) · [If White passes](https://lichess.org/analysis/standard/4k1r1/1r3p2/4nq1p/1p3B2/8/1Q1p2P1/3N2PK/5R2_b_-_-_1_38?color=white)

**Current grader: threat**, key: Qe5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 38...Qe5 39. Qxd3 Rd7 40. Qf3 Rxd2 41. Bxe6 | 0.392 | 2 | threat |
| 38...Rg5 39. Qxd3 Rh5+ 40. Bh3 Qd4 41. Qe2 | 0.346 | -1 | near |
| 38...Nd4 39. Qd5 Rg5 40. Qxb7 Rxf5 41. Qa8+ | 0.284 | -2 | near |
| 38...Re7 39. Bh7 Qe5 40. Bxg8 Qh5+ 41. Kg1 | 0.229 | -5 | near |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # Qf3 leaves a knight hanging on d2 out of desperation to defend the position.

### 18. `anchor-2249528-51-lead1`

Black to move, ES 0.48. [Position](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/3p1B2/6PP/PP4B1/4R1K1_b_-_-_10_25?color=black) · [If Black passes](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/3p1B2/6PP/PP4B1/4R1K1_w_-_-_11_26?color=black)

**Current grader: threat**, key: Re6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 26. Re6 Qxe6 27. dxe6 d3+ 28. Kh1 d2 | 0.276 | 4 | threat |
| 26. b4 Bf8 27. Re6 g6 28. Be5 gxh5 | 0.251 | 0 | near |
| 26. Re8+ Rxe8 27. Qxe8+ Bf8 28. d6 Bxg2 | 0.190 | 0 | near |
| 26. Kh2 Bc8 27. Re8+ Rxe8 28. Qxe8+ Qf8 | 0.108 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # black has to sacrifice the queen to hold on a bit longer

### 19. `anchor-2249528-51`

Black to move, ES 0.47. [Position](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/5B2/3p2PP/PP4BK/4R3_b_-_-_1_26?color=black) · [If Black passes](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/5B2/3p2PP/PP4BK/4R3_w_-_-_2_27?color=black)

**Current grader: threat**, key: Re6

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 27. Re6 Rxd5 28. Re8+ Bf8 29. Rxf8+ Qxf8 | 0.269 | 2 | threat |
| 27. b4 d2 28. Bxd2 Bf8 29. Bf4 Kg8 | 0.150 | 1 | near |
| 27. h4 Kg8 | 0.043 | - | quiet |
| 27. Re8+ Rxe8 28. Qxe8+ Qf8 29. Qg6 Qe7 | 0.043 | 0 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # black has to sacrifice the queen to hold on a bit longer

### 20. `seed-1423`

White to move, ES 0.50. [Position](https://lichess.org/analysis/standard/1k6/8/8/6K1/8/5Rpr/8/8_w_-_-_0_46?color=white) · [If White passes](https://lichess.org/analysis/standard/1k6/8/8/6K1/8/5Rpr/8/8_b_-_-_1_46?color=white)

**Current grader: threat**, key: g2

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 46...g2 47. Rxh3 g1=Q+ 48. Kf4 Qd4+ 49. Kg5 | 0.196 | 3 | threat |
| 46...Kc8 47. Rf1 g2 48. Rg1 Rg3+ 49. Kf4 | 0.001 | 0 | quiet |
| 46...Kc7 47. Rf1 g2 48. Rg1 Rg3+ 49. Kf4 | 0.000 | 0 | quiet |
| 46...Rh8 47. Rxg3 Rg8+ 48. Kh4 Rxg3 49. Kxg3 | 0.000 | -1 | quiet |

**Material search: none**

No opponent move forces a material gain within 4 plies.

Label: t # g2 sacrifices a rook (Rxh3) but leads to an inevitable promotion with check. The material gain for black is real.

## B1. New: the threat move is outside the engine's top four

### 21. `seed-542`

Black to move, ES 0.29. [Position](https://lichess.org/analysis/standard/5r2/1p2k3/2pp4/p1b4p/P1BpPpr1/1N1P1R2/1PP4K/5R2_b_-_-_3_25?color=black) · [If Black passes](https://lichess.org/analysis/standard/5r2/1p2k3/2pp4/p1b4p/P1BpPpr1/1N1P1R2/1PP4K/5R2_w_-_-_4_26?color=black)

**Current grader: unclear**, key: Rh3, Rg1

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 26. Rh3 b5 27. axb5 cxb5 28. Bxb5 Rfg8 | 0.020 | 1 | near |
| 26. Rg1 Bb4 27. Rg2 b5 28. axb5 Rh4+ | 0.011 | 1 | near |
| 26. R1f2 Bb4 27. Nxd4 Bc5 28. c3 b5 | -0.007 | 1 | quiet |
| 26. Nxc5 dxc5 27. Rh3 b5 28. axb5 cxb5 | -0.005 | 1 | quiet |

**Material search: threat**, key: Nxa5

| move | forced gain | best defence found |
|---|---|---|
| Nxa5 | 2 | 26. Nxa5 Rh8 27. Nxb7 Rf8 |
| Rh3 | 1 | 26. Rh3 Rc8 27. Nxc5 dxc5 28. Rxh5 |

Label: n # the material win of a pawn seems completely unforced.

### 22. `anchor-1935422-69-lead5`

Black to move, ES 0.48. [Position](https://lichess.org/analysis/standard/1k1r4/p1p1R1pp/1p3p2/3r4/8/7B/P6P/4R1K1_b_-_-_1_30?color=black) · [If Black passes](https://lichess.org/analysis/standard/1k1r4/p1p1R1pp/1p3p2/3r4/8/7B/P6P/4R1K1_w_-_-_2_31?color=black)

**Current grader: unclear**, key: Kf1

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 31. Bg2 Rd2 32. Rxg7 Rxa2 33. h4 h5 | 0.088 | 0 | quiet |
| 31. a4 c5 32. Kf1 c4 33. Be6 Rd4 | 0.037 | 0 | quiet |
| 31. Kf1 Rd2 32. R1e2 Rxe2 33. Kxe2 g5 | 0.037 | 1 | near |

**Material search: threat**, key: Rxg7

| move | forced gain | best defence found |
|---|---|---|
| Rxg7 | 1 | 31. Rxg7 Rh8 32. Rf7 Rg8+ 33. Kf2 |

Label: t # Rxg7 wins a clean pawn and it's inevitable. But winning the pawn is not the strongest move for white, doubling rooks on the 7th rank is better.

### 23. `anchor-2568826-25`

Black to move, ES 0.55. [Position](https://lichess.org/analysis/standard/r1bq1rk1/1p1nbppp/p3p3/4P3/BPPp4/P7/5PPP/RNBQR1K1_b_-_-_0_13?color=black) · [If Black passes](https://lichess.org/analysis/standard/r1bq1rk1/1p1nbppp/p3p3/4P3/BPPp4/P7/5PPP/RNBQR1K1_w_-_-_1_14?color=black)

**Current grader: unclear**, key: c5, Bb2

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 14. c5 a5 15. Bb2 Nb8 16. Re4 Qc7 | 0.161 | 0 | near |
| 14. Bb2 b5 15. cxb5 a5 16. Bc2 axb4 | 0.134 | 1 | near |
| 14. Qd3 a5 15. Nd2 Qc7 16. Bc2 g6 | 0.117 | 0 | quiet |
| 14. Nd2 a5 15. Rb1 axb4 16. axb4 Qc7 | 0.097 | 0 | quiet |

**Material search: threat**, key: Qxd4

| move | forced gain | best defence found |
|---|---|---|
| Qxd4 | 1 | 14. Qxd4 Kh8 15. Bxd7 Bxd7 |
| Re4 | 1 | 14. Re4 Qc7 15. Bxd7 Bxd7 16. Qxd4 |
| Qg4 | 1 | 14. Qg4 Kh8 15. Qxd4 Kg8 |

Label: t # Qxd4 wins a pawn

### 24. `seed-1225`

Black to move, ES 0.52. [Position](https://lichess.org/analysis/standard/r1bq1rk1/b1p2ppp/p1n1pn2/1p6/8/1PNP1NP1/P1P2PBP/R1BQ1RK1_b_-_-_1_12?color=black) · [If Black passes](https://lichess.org/analysis/standard/r1bq1rk1/b1p2ppp/p1n1pn2/1p6/8/1PNP1NP1/P1P2PBP/R1BQ1RK1_w_-_-_2_13?color=black)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 13. Bg5 h6 14. Bh4 Ne7 15. Bxf6 gxf6 | 0.061 | 0 | quiet |
| 13. Qe2 Rb8 14. Be3 Bxe3 15. Qxe3 h6 | 0.031 | 0 | quiet |
| 13. Qe1 Rb8 14. Be3 Bb6 15. Rd1 Bxe3 | 0.026 | 0 | quiet |

**Material search: threat**, key: Ne5

| move | forced gain | best defence found |
|---|---|---|
| Ne5 | 2 | 13. Ne5 Nxe5 14. Bxa8 Kh8 |

Label: u # the tactic works for white and wins a rook on a8 for a knight. But it leaves white in a bad position. I'm not sure how to classify real material threats which, when executed, backfire a few moves later.

### 25. `anchor-2227134-65-lead4`

Black to move, ES 0.26. [Position](https://lichess.org/analysis/standard/r1q1k2r/p3bp2/3p2p1/3Qp1np/1Pp1P3/P7/3B1PBN/1R3RK1_b_kq_-_1_29?color=black) · [If Black passes](https://lichess.org/analysis/standard/r1q1k2r/p3bp2/3p2p1/3Qp1np/1Pp1P3/P7/3B1PBN/1R3RK1_w_kq_-_2_30?color=black)

**Current grader: unclear**, key: Rbc1, Rfc1, Kh1

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 30. Rbc1 O-O 31. Rxc4 Qe6 32. Qd3 Kg7 | 0.029 | 1 | near |
| 30. Rfc1 Qd8 31. Rxc4 O-O 32. Kh1 Kg7 | 0.025 | 1 | near |
| 30. a4 O-O 31. Rfc1 Qd8 32. Nf3 Ne6 | 0.019 | 0 | quiet |
| 30. Kh1 O-O 31. Rfc1 Ne6 32. Rxc4 Qd8 | 0.006 | 1 | near |

**Material search: threat**, key: Bxg5

| move | forced gain | best defence found |
|---|---|---|
| Bxg5 | 1 | 30. Bxg5 Bxg5 31. Qxd6 Qb8 |
| Qb5+ | 1 | 30. Qb5+ Kf8 31. Rfc1 Rg8 32. Bxg5 Bxg5 33. Rxc4 |
| Be3 | 1 | 30. Be3 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Kh1 | 1 | 30. Kh1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| ... 12 more moves with a forced gain | | |

Label: t # Bxg5 forces a recapture with the bishop, leaving the pawn on d6 undefended, which is then captured by the queen (Qxd6). 

### 26. `seed-551`

Black to move, ES 0.28. [Position](https://lichess.org/analysis/standard/r2q1rk1/p2bnppp/Q7/3p4/2BP4/B1P1P3/P4PPP/R3K1NR_b_KQ_-_0_14?color=black) · [If Black passes](https://lichess.org/analysis/standard/r2q1rk1/p2bnppp/Q7/3p4/2BP4/B1P1P3/P4PPP/R3K1NR_w_KQ_-_1_15?color=black)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 15. Bb5 Rb8 16. Bxd7 Qxd7 17. Nf3 Rfc8 | 0.116 | 0 | quiet |
| 15. Bd3 Re8 16. Bxe7 Rxe7 17. Qa3 Rb8 | 0.111 | 0 | quiet |
| 15. Be2 Re8 16. Qd3 Nf5 17. Nf3 Rb8 | 0.098 | 0 | quiet |
| 15. Bb3 Rb8 16. Qd3 Bb5 17. Qd2 Re8 | 0.086 | 0 | quiet |

**Material search: threat**, key: Bxe7

| move | forced gain | best defence found |
|---|---|---|
| Bxe7 | 1 | 15. Bxe7 Qxe7 16. Bxd5 Rac8 |

Label: t # this is a capture the defender tactic. Bxe7 captures the knight which defends the pawn on d5. 

## B2. New: in the top four, costs under 0.05 ES

### 27. `seed-463`

White to move, ES 0.15. [Position](https://lichess.org/analysis/standard/r3r1k1/4Rpp1/p2B3p/1p6/2b3P1/7P/P1B2P2/6K1_w_-_-_5_31?color=white) · [If White passes](https://lichess.org/analysis/standard/r3r1k1/4Rpp1/p2B3p/1p6/2b3P1/7P/P1B2P2/6K1_b_-_-_6_31?color=white)

**Current grader: unclear**, key: Rxe7, Bxa2

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 31...Rxe7 32. Bxe7 Bxa2 33. f4 Bc4 34. Bf5 | 0.041 | 1 | near |
| 31...Bxa2 32. Rxe8+ Rxe8 33. Bb4 Rc8 34. Bd3 | 0.026 | 1 | near |
| 31...Rad8 32. Rxe8+ Rxe8 33. a3 Re2 34. Bf5 | 0.017 | 0 | quiet |
| 31...Bd5 32. a4 bxa4 33. Bxa4 Rxe7 34. Bxe7 | 0.013 | 0 | quiet |

**Material search: threat**, key: Rxe7, Bxa2

| move | forced gain | best defence found |
|---|---|---|
| Rxe7 | 1 | 31...Rxe7 32. Bxe7 Bxa2 33. Bd6 |
| Bxa2 | 1 | 31...Bxa2 32. Rxe8+ Rxe8 33. Bc7 Kh8 |

Label: t # Bxa2 is a direct threat to win a pawn. Rxe7 is not a direct threat, it just exchanges rooks before capturing the pawn with Bxa2.

### 28. `anchor-2261400-47`

Black to move, ES 0.88. [Position](https://lichess.org/analysis/standard/3rr1k1/pp3ppp/3p4/3Q1n2/2P3q1/PP4P1/3R1PK1/7R_b_-_-_9_24?color=black) · [If Black passes](https://lichess.org/analysis/standard/3rr1k1/pp3ppp/3p4/3Q1n2/2P3q1/PP4P1/3R1PK1/7R_w_-_-_10_25?color=black)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 25. Rd3 h5 26. Rf3 g6 27. Rf4 Qg5 | 0.052 | 0 | quiet |
| 25. Rh3 h5 26. Rd3 g6 27. a4 h4 | 0.028 | 0 | quiet |
| 25. Kf1 h5 26. Rd3 g6 27. Kg2 h4 | 0.022 | 0 | quiet |
| 25. Qxb7 d5 | 0.011 | - | quiet |

**Material search: threat**, key: Qxb7

| move | forced gain | best defence found |
|---|---|---|
| Qxb7 | 1 | 25. Qxb7 Re7 26. Qc6 Kh8 |

Label: u # Qxb7 wins a pawn but the should rather defend with Qf3 instead of getting distracted with material gains.

### 29. `anchor-268620-47`

Black to move, ES 0.10. [Position](https://lichess.org/analysis/standard/3r1rk1/p6p/4pPp1/1p4P1/4R3/2P5/PP3PP1/1K3B1R_b_-_-_0_24?color=black) · [If Black passes](https://lichess.org/analysis/standard/3r1rk1/p6p/4pPp1/1p4P1/4R3/2P5/PP3PP1/1K3B1R_w_-_-_1_25?color=black)

**Current grader: unclear**, key: Rxe6, Bxb5, Be2

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 25. Rxe6 Rd5 26. Re7 h5 27. gxh6 Kh8 | 0.024 | 2 | near |
| 25. Rd4 a6 26. Be2 Rxd4 27. cxd4 Rc8 | 0.019 | 0 | quiet |
| 25. Bxb5 Rd5 26. Bc4 Rxg5 27. Rxe6 Kh8 | 0.017 | 1 | near |
| 25. Be2 Rd5 26. f4 Rfd8 27. Rxe6 Rf5 | 0.014 | 1 | near |

**Material search: threat**, key: Bxb5, Rxe6

| move | forced gain | best defence found |
|---|---|---|
| Bxb5 | 1 | 25. Bxb5 Rd6 26. Bc4 Re8 |
| Rxe6 | 1 | 25. Rxe6 Rd5 26. f4 Kh8 |
| Re5 | 1 | 25. Re5 Kh8 26. Bxb5 Rb8 |
| c4 | 1 | 25. c4 bxc4 26. Bxc4 Kh8 27. Bxe6 |
| ... 1 more moves with a forced gain | | |

Label: t # Rxe6 and Bxb5 are both valid threats to win different pawns.

### 30. `seed-1432`

Black to move, ES 0.19. [Position](https://lichess.org/analysis/standard/rq1b1rk1/p2n1ppp/1p1P4/2p1P3/2B5/5Q2/P4PPP/R1B1R1K1_b_-_-_0_17?color=black) · [If Black passes](https://lichess.org/analysis/standard/rq1b1rk1/p2n1ppp/1p1P4/2p1P3/2B5/5Q2/P4PPP/R1B1R1K1_w_-_-_1_18?color=black)

**Current grader: unclear**, key: Bd5, Rb1

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 18. Bf4 b5 19. Bd5 Nb6 20. e6 fxe6 | 0.041 | 0 | quiet |
| 18. Bd5 Nxe5 19. Rxe5 Qxd6 20. Bf4 Bf6 | 0.037 | 1 | near |
| 18. Rb1 b5 19. Rxb5 Ba5 20. Re4 Nxe5 | 0.026 | 1 | near |
| 18. Bb2 a6 19. Bd5 Ra7 20. Rad1 Bg5 | 0.029 | 0 | quiet |

**Material search: threat**, key: Bd5, Qg3

| move | forced gain | best defence found |
|---|---|---|
| Bd5 | 2 | 18. Bd5 Nxe5 19. Rxe5 Qxd6 20. Bxf7+ Rxf7 21. Qxa8 Qxe5 22. Qxd8+ Rf8 |
| Qg3 | 2 | 18. Qg3 Nxe5 19. Qxe5 Kh8 |
| Bb5 | 1 | 18. Bb5 Nxe5 19. Rxe5 Qxd6 |
| Qg4 | 1 | 18. Qg4 Nxe5 19. Rxe5 Qxd6 |
| ... 2 more moves with a forced gain | | |

Label: t # Bd5 traps a rook and Qg3 forces a knight sacrifice (Nxe5). The knight has to be saccrificed either way to hold on.

### 31. `seed-786`

White to move, ES 0.36. [Position](https://lichess.org/analysis/standard/r4rk1/1b2qpbp/p2pp1p1/np1P2P1/5P2/2PB1N2/PP5P/R1B1QRK1_w_-_-_1_16?color=white) · [If White passes](https://lichess.org/analysis/standard/r4rk1/1b2qpbp/p2pp1p1/np1P2P1/5P2/2PB1N2/PP5P/R1B1QRK1_b_-_-_2_16?color=white)

**Current grader: unclear**, key: Bxd5, Qd7

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 16...Bxd5 17. h4 Qb7 18. Nh2 Bc4 19. Bxc4 | 0.042 | 1 | near |
| 16...Rae8 17. dxe6 fxe6 18. Nh4 Qd7 19. Be4 | 0.026 | 0 | quiet |
| 16...Qc7 17. dxe6 | 0.020 | -1 | quiet |
| 16...Qd7 17. h4 Bxd5 18. Nh2 Bc4 19. Bxc4 | 0.023 | 1 | near |

**Material search: threat**, key: Bxd5

| move | forced gain | best defence found |
|---|---|---|
| Bxd5 | 1 | 16...Bxd5 17. Nh4 Kh8 18. Nf3 |

Label: t # Clean win of a pawn and the best engine move

### 32. `seed-1042`

Black to move, ES 0.11. [Position](https://lichess.org/analysis/standard/rn5r/pQ2nkpp/2p1bpq1/8/4P3/2N2N2/PPP2PPP/2KR1B1R_b_-_-_0_14?color=black) · [If Black passes](https://lichess.org/analysis/standard/rn5r/pQ2nkpp/2p1bpq1/8/4P3/2N2N2/PPP2PPP/2KR1B1R_w_-_-_1_15?color=black)

**Current grader: unclear**, key: Qxa8, a3, h4, Kb1

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 15. Qxa8 c5 16. Qxa7 Nc6 17. Qxc5 Rb8 | 0.039 | 7 | near |
| 15. a3 Nd7 16. Rxd7 Bxd7 17. Qxd7 Rhd8 | 0.009 | 1 | near |
| 15. h4 Nd7 16. Rxd7 Bxd7 17. Qxd7 Rhd8 | 0.008 | 1 | near |
| 15. Kb1 Nd7 16. Rxd7 Bxd7 17. Qxd7 Rhd8 | 0.004 | 1 | near |

**Material search: threat**, key: Qxa8, Ne5+, Nd4

| move | forced gain | best defence found |
|---|---|---|
| Qxa8 | 5 | 15. Qxa8 a6 16. Bxa6 Qxg2 |
| Ne5+ | 2 | 15. Ne5+ fxe5 16. Qxa8 Qh6+ 17. Kb1 Bg4 |
| Nd4 | 2 | 15. Nd4 Qg5+ 16. Kb1 Bxa2+ 17. Kxa2 Qa5+ 18. Kb3 |
| Ng1 | 1 | 15. Ng1 Nd7 16. Rxd7 Bxd7 17. Qxd7 |
| ... 19 more moves with a forced gain | | |

Label: t

## B3. New: in the top four, costs 0.05 to 0.15 ES

### 33. `seed-664`

Black to move, ES 0.33. [Position](https://lichess.org/analysis/standard/r1b1k2r/ppppnppp/1b2p3/2P1P3/1P5q/P4Q2/3N1PPP/R1B1KB1R_b_KQkq_-_0_10?color=black) · [If Black passes](https://lichess.org/analysis/standard/r1b1k2r/ppppnppp/1b2p3/2P1P3/1P5q/P4Q2/3N1PPP/R1B1KB1R_w_KQkq_-_1_11?color=black)

**Current grader: unclear**, key: Ne4, Bb2, Rb1, Qc3

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 11. Ne4 Ng6 12. Bg5 Nxe5 13. Bxh4 Nxf3+ | 0.142 | 2 | near |
| 11. Bb2 Bxc5 12. bxc5 Rb8 13. Qg3 Qxg3 | 0.120 | 2 | near |
| 11. Rb1 f6 12. exf6 Qxf6 13. cxb6 axb6 | 0.109 | 2 | near |
| 11. Qc3 Nd5 12. Qg3 Qxg3 13. hxg3 Bxc5 | 0.089 | 2 | near |

**Material search: threat**, key: cxb6, Qd3, Qc3, Qb3, Nb3, Bb2, Ra2, Rb1, g4

| move | forced gain | best defence found |
|---|---|---|
| Qd3 | 2 | 11. Qd3 Bxc5 12. bxc5 Rg8 |
| Qc3 | 2 | 11. Qc3 Bxc5 12. bxc5 Rg8 |
| Qb3 | 2 | 11. Qb3 Bxc5 12. bxc5 Rg8 |
| Nb3 | 2 | 11. Nb3 Bxc5 12. bxc5 Rg8 |
| ... 12 more moves with a forced gain | | |

Label: t # the only threat is capturing the trapped bishop with cxb6. Everything else is just delaying the inevitable capture of the bishop.

### 34. `anchor-1624920-22-lead2`

White to move, ES 0.21. [Position](https://lichess.org/analysis/standard/r1bq1rk1/pppp1pb1/6pp/3nn3/4P1P1/2N2P2/PPP4P/R1BQKB1R_w_KQ_-_0_10?color=white) · [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/pppp1pb1/6pp/3nn3/4P1P1/2N2P2/PPP4P/R1BQKB1R_b_KQ_-_1_10?color=white)

**Current grader: unclear**, key: Nxc3, Qh4+

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 10...Nxc3 11. bxc3 Qh4+ 12. Ke2 d5 13. Qe1 | 0.147 | 0 | near |
| 10...Qh4+ 11. Ke2 Nxc3+ 12. bxc3 d5 13. Qe1 | 0.142 | 0 | near |
| 10...Nb6 11. Kf2 d5 12. exd5 Re8 13. Kg3 | 0.094 | -1 | quiet |
| 10...Nb4 11. Bf4 d5 12. Nxd5 Nxd5 13. Qxd5 | 0.091 | -1 | quiet |

**Material search: threat**, key: Nxc3

| move | forced gain | best defence found |
|---|---|---|
| Nxc3 | 1 | 10...Nxc3 11. bxc3 Nxg4 12. fxg4 Bxc3+ 13. Bd2 Bxa1 14. Qxa1 |
| Qh4+ | 1 | 10...Qh4+ 11. Ke2 Nxc3+ 12. bxc3 Nxg4 13. Ba3 |

Label: u 

### 35. `seed-1295`

Black to move, ES 0.19. [Position](https://lichess.org/analysis/standard/r3k2r/ppp2ppp/2n1q3/8/3P3P/2NQ4/PPP1B3/R3K1R1_b_Qkq_-_6_17?color=black) · [If Black passes](https://lichess.org/analysis/standard/r3k2r/ppp2ppp/2n1q3/8/3P3P/2NQ4/PPP1B3/R3K1R1_w_Qkq_-_7_18?color=black)

**Current grader: unclear**, key: d5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 18. d5 Qh6 19. dxc6 Qxh4+ 20. Qg3 Qxg3+ | 0.084 | 2 | near |
| 18. O-O-O Qh6+ 19. Kb1 O-O-O 20. d5 Kb8 | 0.048 | 0 | quiet |
| 18. Qd2 O-O-O 19. d5 Qf6 20. O-O-O Rhe8 | 0.029 | 0 | quiet |
| 18. Rf1 O-O-O 19. d5 Qh6 20. Qf5+ Kb8 | 0.005 | 0 | quiet |

**Material search: threat**, key: Rxg7, d5

| move | forced gain | best defence found |
|---|---|---|
| d5 | 2 | 18. d5 Qe7 19. dxc6 bxc6 |
| Rxg7 | 1 | 18. Rxg7 Kf8 19. Rxh7 Rxh7 20. Qxh7 Nxd4 |

Label: t # both are threats winning material. Rxg7 wins a pawn right away. d5 forks a knight and the queen with a pawn to win the knight for the pawn next turn.

### 36. `seed-159`

White to move, ES 0.49. [Position](https://lichess.org/analysis/standard/1k1rr3/1p3ppp/2b5/p2Nn3/4P3/1P2KB2/P5PP/2RR4_w_-_-_2_23?color=white) · [If White passes](https://lichess.org/analysis/standard/1k1rr3/1p3ppp/2b5/p2Nn3/4P3/1P2KB2/P5PP/2RR4_b_-_-_3_23?color=white)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 23...Nxf3 24. Kxf3 f5 25. Nc3 Rxd1 26. Rxd1 | 0.069 | 0 | quiet |
| 23...Bxd5 24. Rxd5 Rxd5 25. exd5 Nxf3+ 26. Kxf3 | 0.004 | 0 | quiet |
| 23...Rd7 24. Nc3 Rde7 25. Kf4 f6 26. Kg3 | 0.003 | 0 | quiet |
| 23...Ng6 24. Nf4 Nxf4 25. Kxf4 Rxd1 26. Rxd1 | 0.001 | 0 | quiet |

**Material search: threat**, key: Bxd5, Nxf3

| move | forced gain | best defence found |
|---|---|---|
| Bxd5 | 1 | 23...Bxd5 24. exd5 Ng4+ 25. Kf4 Nxh2 |
| Nxf3 | 1 | 23...Nxf3 24. Kxf3 f5 25. Nb6 Rxd1 26. Rxd1 fxe4+ 27. Kg4 |

Label: u # I think Bxd5 leads to a win of a pawn down the line, but taking that pawn is not even the best move necessarily.

## B4. New: in the top four, costs 0.15 or more (current: near)

### 37. `anchor-1637629-57`

Black to move, ES 0.78. [Position](https://lichess.org/analysis/standard/r2q2k1/2pr2pp/5p2/pp1Pp3/1b2NP2/1P4QP/6P1/R2R2K1_b_-_-_1_29?color=black) · [If Black passes](https://lichess.org/analysis/standard/r2q2k1/2pr2pp/5p2/pp1Pp3/1b2NP2/1P4QP/6P1/R2R2K1_w_-_-_2_30?color=black)

**Current grader: unclear**, key: fxe5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 30. fxe5 fxe5 31. Rac1 Bd6 32. Rf1 a4 | 0.153 | 0 | near |
| 30. Qg4 Rf7 31. f5 Kh8 32. Rac1 Rd7 | 0.089 | 0 | quiet |
| 30. Rac1 exf4 31. Qxf4 Qe8 32. Rxc7 Rxc7 | 0.055 | -2 | quiet |
| 30. Qd3 exf4 31. Rac1 Qe8 32. Qxb5 f3 | 0.037 | 0 | quiet |

**Material search: threat**, key: fxe5

| move | forced gain | best defence found |
|---|---|---|
| fxe5 | 1 | 30. fxe5 fxe5 31. Qxe5 Kh8 |

Label: u # fxe5 is a real material win, but realizing it with Qxe5 is a blunder.

### 38. `seed-1016`

White to move, ES 0.59. [Position](https://lichess.org/analysis/standard/4rk2/pp1q2bp/3p1p2/2pBn3/2P4p/PPBPRbP1/5P1P/4Q1K1_w_-_-_0_27?color=white) · [If White passes](https://lichess.org/analysis/standard/4rk2/pp1q2bp/3p1p2/2pBn3/2P4p/PPBPRbP1/5P1P/4Q1K1_b_-_-_1_27?color=white)

**Current grader: unclear**, key: Qh3, Bxd5, Re7, Bh5

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 27...Qh3 28. Qf1 Qxf1+ 29. Kxf1 Bxd5 30. cxd5 | 0.432 | 0 | near |
| 27...Bxd5 28. Bxe5 dxe5 29. cxd5 h3 30. Qf1 | 0.432 | 0 | near |
| 27...Re7 28. Rxe5 Rxe5 29. Bxe5 Bxd5 30. cxd5 | 0.393 | 0 | near |
| 27...Bh5 28. Bxe5 dxe5 29. Re4 h3 30. Qe3 | 0.392 | 0 | near |

**Material search: threat**, key: Bxd5

| move | forced gain | best defence found |
|---|---|---|
| Bxd5 | 1 | 27...Bxd5 28. cxd5 hxg3 29. Bxe5 dxe5 |

Label: n # I don't see a short-term material win here.

### 39. `seed-1109`

White to move, ES 0.48. [Position](https://lichess.org/analysis/standard/r3qrk1/p1p2ppp/5n2/3Pbb2/1p1nNB2/1B1P4/PPP2PPP/R2QR1K1_w_-_-_0_13?color=white) · [If White passes](https://lichess.org/analysis/standard/r3qrk1/p1p2ppp/5n2/3Pbb2/1p1nNB2/1B1P4/PPP2PPP/R2QR1K1_b_-_-_1_13?color=white)

**Current grader: unclear**, key: Bxe4, Bxf4, Nxe4

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 13...Bxe4 14. Bxe5 Qxe5 15. dxe4 Nxb3 16. cxb3 | 0.228 | 0 | near |
| 13...Bxf4 14. Nxf6+ gxf6 15. Rxe8 Raxe8 16. c3 | 0.174 | -1 | near |
| 13...Nxe4 14. dxe4 Bd7 15. Bxe5 Qxe5 16. f4 | 0.150 | 0 | near |
| 13...Bg6 14. Nxf6+ gxf6 15. h4 Bxf4 16. Rxe8 | 0.143 | -1 | quiet |

**Material search: threat**, key: Bxe4

| move | forced gain | best defence found |
|---|---|---|
| Bxe4 | 1 | 13...Bxe4 14. Bxe5 Nxb3 15. cxb3 Qxe5 16. dxe4 Nxe4 |

Label: u # complicated, above my paygrade

### 40. `anchor-1120856-80`

White to move, ES 0.50. [Position](https://lichess.org/analysis/standard/2k5/pp2R1p1/q6p/8/P4P2/3Rn1P1/1P2K2P/1r6_w_-_-_19_41?color=white) · [If White passes](https://lichess.org/analysis/standard/2k5/pp2R1p1/q6p/8/P4P2/3Rn1P1/1P2K2P/1r6_b_-_-_20_41?color=white)

**Current grader: unclear**, key: Rxb2+, Nd5, Nf5, Re1+

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 41...Rxb2+ 42. Kxe3 Qb6+ 43. Rd4 Rb3+ 44. Ke4 | 0.461 | -2 | near |
| 41...Nd5 42. Re8+ Kc7 43. Kd2 Qc4 44. Rxd5 | 0.454 | 0 | near |
| 41...Nf5 42. Re8+ Kc7 43. Kd2 Rxb2+ 44. Kc3 | 0.438 | 1 | near |
| 41...Re1+ 42. Kxe1 Qxd3 43. a5 Qf1+ 44. Kd2 | 0.437 | 0 | near |

**Material search: threat**, key: Nf5

| move | forced gain | best defence found |
|---|---|---|
| Nf5 | 2 | 41...Nf5 42. Re8+ Kc7 43. Rd8 Rxb2+ 44. Kf3 Rxh2 |
| Nd5 | 1 | 41...Nd5 42. Re8+ Kd7 43. Re3 Rxb2+ 44. Kf3 |

Label: u # the gain is real but seems quite unrelated to the move Nf5

## B5. New: the engine scores the move as good for the player

### 41. `seed-595`

Black to move, ES 0.16. [Position](https://lichess.org/analysis/standard/5k2/ppp2prp/2q1nQ2/4p3/4P3/2P3P1/PP5P/4RR1K_b_-_-_7_23?color=black) · [If Black passes](https://lichess.org/analysis/standard/5k2/ppp2prp/2q1nQ2/4p3/4P3/2P3P1/PP5P/4RR1K_w_-_-_8_24?color=black)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 24. Qxe5 Kg8 25. Qd5 Qb6 26. b3 h6 | -0.004 | 1 | quiet |
| 24. Rf5 Kg8 25. Qxe5 b6 26. Qd5 Qe8 | -0.001 | 1 | quiet |
| 24. b3 a5 25. Qxe5 Kg8 26. Rf3 h6 | -0.008 | 1 | quiet |
| 24. a3 Kg8 25. Qxe5 Rg5 26. Qf6 Qd7 | -0.008 | 1 | quiet |

**Material search: threat**, key: Qxe5

| move | forced gain | best defence found |
|---|---|---|
| Qxe5 | 1 | 24. Qxe5 Kg8 25. Qf6 Kh8 |
| Rf5 | 1 | 24. Rf5 Kg8 25. Rxe5 Kh8 |
| a3 | 1 | 24. a3 Kg8 25. Qxe5 Kf8 |

Label: t

### 42. `anchor-404989-117`

Black to move, ES 0.12. [Position](https://lichess.org/analysis/standard/8/8/1P6/4K3/8/8/4k3/8_b_-_-_0_59?color=black) · [If Black passes](https://lichess.org/analysis/standard/8/8/1P6/4K3/8/8/4k3/8_w_-_-_1_60?color=black)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 60. Kd5 Kf3 61. Kd4 Kf4 62. b7 Kf3 | -0.007 | 0 | quiet |
| 60. b7 Kd2 61. Kd4 Kc2 62. Kc4 Kd2 | -0.002 | 0 | quiet |
| 60. Ke4 Kd2 61. b7 Ke2 62. Kd4 Kf3 | -0.006 | 0 | quiet |
| 60. Ke6 Kf2 61. Kd6 Kf3 62. b7 Ke4 | -0.007 | 0 | quiet |

**Material search: threat**, key: Kf6, Ke6, Kd6, Kf5, Kd5, Kf4, Ke4, Kd4, b7

| move | forced gain | best defence found |
|---|---|---|
| Kf6 | 8 | 60. Kf6 Kf3 61. Kg7 Kg4 |
| Ke6 | 8 | 60. Ke6 Kf3 61. Kf7 Kg4 |
| Kd6 | 8 | 60. Kd6 Kf3 61. Ke7 Kg4 |
| Kf5 | 8 | 60. Kf5 Kf3 61. Kg6 Kg4 |
| ... 5 more moves with a forced gain | | |

Label: t # the only real and inevitable threat is b7 which leads to a promotion of the pawn next turn. All other moves are irrelevant, only two kings and a pawn are on the board. b7 is still a real threat, although an unstoppable one.

### 43. `anchor-1369436-88-lead2`

White to move, ES 0.50. [Position](https://lichess.org/analysis/standard/1R6/6p1/7p/3kP3/6PP/8/1p4K1/1r6_w_-_-_9_43?color=white) · [If White passes](https://lichess.org/analysis/standard/1R6/6p1/7p/3kP3/6PP/8/1p4K1/1r6_b_-_-_10_43?color=white)

**Current grader: none**

| engine line | cost (ES) | material @4 plies | kind |
|---|---|---|---|
| 43...Kxe5 44. Rb7 g5 45. hxg5 hxg5 46. Rb5+ | -0.003 | 1 | quiet |
| 43...g5 44. e6 Kxe6 45. hxg5 hxg5 46. Rb5 | -0.003 | 1 | quiet |
| 43...Ke6 44. h5 Kxe5 45. Rb7 Kf4 46. Rf7+ | -0.003 | 1 | quiet |
| 43...g6 44. e6 Kxe6 45. g5 h5 46. Rb7 | -0.003 | 1 | quiet |

**Material search: threat**, key: Kxe5

| move | forced gain | best defence found |
|---|---|---|
| Kxe5 | 1 | 43...Kxe5 44. Rb7 Kf6 45. Rb8 |

Label: t

## Review: regraded under D-55 to D-65 (2026-12-06)

The labelled positions above that matter for the false-positive tally, regraded with the current grader (recorded lines and material search, rules through D-65). "If X passes" opens the position after the player passes, from the player's side; "Game" opens the source game on lichess at the question, before the move that was played. The numbers point back to the entries above, which keep the position and pass links. Test: `m` material test (a forced win), `e` engine test (stand-out). "Asked" is whether the position is still inside the question band (D-56).

### R1. Labelled no threat, graded threat

The grader calls a threat where you saw none.

| # | position | your label | asked | verdict now | key now (test) | links |
|---|---|---|---|---|---|---|
| 6 | `anchor-820226-25` | n # complicated engine stuff, I don't see an obvious threat | yes | threat | Ne4 (e) | [If Black passes](https://lichess.org/analysis/standard/r2q2k1/ppp1p2p/2n1brp1/3n4/2B5/1P3N1P/P1PN1PP1/R2Q1RK1_w_-_-_2_14?color=black) · [Game](https://lichess.org/z9rChSMV/black#25) (played Qd6) |
| 38 | `seed-1016` | n # I don't see a short-term material win here. | yes | threat | Bxd5 (m) | [If White passes](https://lichess.org/analysis/standard/4rk2/pp1q2bp/3p1p2/2pBn3/2P4p/PPBPRbP1/5P1P/4Q1K1_b_-_-_1_27?color=white) · [Game](https://lichess.org/stuTIZA0/white#52) (played gxh4) |
| 21 | `seed-542` | n # the material win of a pawn seems completely unforced. | no | threat | Rh3 (m), Nxa5 (m) | [If Black passes](https://lichess.org/analysis/standard/5r2/1p2k3/2pp4/p1b4p/P1BpPpr1/1N1P1R2/1PP4K/5R2_w_-_-_4_26?color=black) · [Game](https://lichess.org/pTdY477B/black#49) (played Bb6) |

### R2. Labelled unclear, graded threat

All four come in through the material test.

| # | position | your label | asked | verdict now | key now (test) | links |
|---|---|---|---|---|---|---|
| 24 | `seed-1225` | u # the tactic works for white and wins a rook on a8 for a knight. But it leaves white in a bad position. I'm not sure how to classify real material threats which, when executed, backfire a few moves later. | yes | threat | Ne5 (m) | [If Black passes](https://lichess.org/analysis/standard/r1bq1rk1/b1p2ppp/p1n1pn2/1p6/8/1PNP1NP1/P1P2PBP/R1BQ1RK1_w_-_-_2_13?color=black) · [Game](https://lichess.org/HpM7dcN3/black#23) (played Bb7) |
| 36 | `seed-159` | u # I think Bxd5 leads to a win of a pawn down the line, but taking that pawn is not even the best move necessarily. | yes | threat | Nxf3 (m), Bxd5 (m) | [If White passes](https://lichess.org/analysis/standard/1k1rr3/1p3ppp/2b5/p2Nn3/4P3/1P2KB2/P5PP/2RR4_b_-_-_3_23?color=white) · [Game](https://lichess.org/Al15K26t/white#44) (played Kf4) |
| 39 | `seed-1109` | u # complicated, above my paygrade | yes | threat | Bxe4 (m) | [If White passes](https://lichess.org/analysis/standard/r3qrk1/p1p2ppp/5n2/3Pbb2/1p1nNB2/1B1P4/PPP2PPP/R2QR1K1_b_-_-_1_13?color=white) · [Game](https://lichess.org/3CLZJioY/white#24) (played Nxf6+) |
| 40 | `anchor-1120856-80` | u # the gain is real but seems quite unrelated to the move Nf5 | yes | threat | Nd5 (m), Nf5 (m) | [If White passes](https://lichess.org/analysis/standard/2k5/pp2R1p1/q6p/8/P4P2/3Rn1P1/1P2K2P/1r6_b_-_-_20_41?color=white) · [Game](https://lichess.org/GXVcZDDW/white#80) (played Rxe3) |

### R3. Threat, but the key holds moves you did not name

The material is lost whatever the opponent plays first, so waiting moves also "force" the win within 4 plies and land in the key (shown as "Also a threat" in the solution).

| # | position | your label | asked | verdict now | key now (test) | links |
|---|---|---|---|---|---|---|
| 33 | `seed-664` | t # the only threat is capturing the trapped bishop with cxb6. Everything else is just delaying the inevitable capture of the bishop. | yes | threat | Ne4 (m), Bb2 (m), Rb1 (m), Qc3 (m), cxb6 (m), Qe4 (m), Qg3 (m), Qd3 (m), Qb3 (m), Qe2 (m), Nc4 (m), Nb3 (m), Be2 (m), Kd1 (m), Ra2 (m), g4 (m) | [If Black passes](https://lichess.org/analysis/standard/r1b1k2r/ppppnppp/1b2p3/2P1P3/1P5q/P4Q2/3N1PPP/R1B1KB1R_w_KQkq_-_1_11?color=black) · [Game](https://lichess.org/0aw5uDMj/black#19) (played Qd4) |
| 25 | `anchor-2227134-65-lead4` | t # Bxg5 forces a recapture with the bishop, leaving the pawn on d6 undefended, which is then captured by the queen (Qxd6). | no | threat | Rbc1 (m), Rfc1 (m), a4 (m), Kh1 (m), Bxg5 (m), Qb5+ (m), Be3 (m), Rfe1 (m), Rfd1 (m), Rb2 (m), Rbe1 (m), Rbd1 (m), Ra1 (m), b5 (m), f3 (m), f4 (m) | [If Black passes](https://lichess.org/analysis/standard/r1q1k2r/p3bp2/3p2p1/3Qp1np/1Pp1P3/P7/3B1PBN/1R3RK1_w_kq_-_2_30?color=black) · [Game](https://lichess.org/ZfUhv2vk/black#57) (played Ne6) |
| 42 | `anchor-404989-117` | t # the only real and inevitable threat is b7 which leads to a promotion of the pawn next turn. All other moves are irrelevant, only two kings and a pawn are on the board. b7 is still a real threat, although an unstoppable one. | no | threat | Kd5 (m), b7 (m), Ke4 (m), Ke6 (m), Kf6 (m), Kd6 (m), Kf5 (m), Kf4 (m), Kd4 (m) | [If Black passes](https://lichess.org/analysis/standard/8/8/1P6/4K3/8/8/4k3/8_w_-_-_1_60?color=black) · [Game](https://lichess.org/HxOMesr5/black#117) (played Kd2) |
| 30 | `seed-1432` | t # Bd5 traps a rook and Qg3 forces a knight sacrifice (Nxe5). The knight has to be saccrificed either way to hold on. | no | threat | Bf4 (m), Bd5 (m), Bb5 (m), Qg4 (m), Qh3 (m), Qg3 (m) | [If Black passes](https://lichess.org/analysis/standard/rq1b1rk1/p2n1ppp/1p1P4/2p1P3/2B5/5Q2/P4PPP/R1B1R1K1_w_-_-_1_18?color=black) · [Game](https://lichess.org/0fNE6dYr/black#33) (played Kh8) |
| 29 | `anchor-268620-47` | t # Rxe6 and Bxb5 are both valid threats to win different pawns. | no | threat | Rxe6 (m), Bxb5 (m), Re5 (m), c4 (m), f4 (m) | [If Black passes](https://lichess.org/analysis/standard/3r1rk1/p6p/4pPp1/1p4P1/4R3/2P5/PP3PP1/1K3B1R_w_-_-_1_25?color=black) · [Game](https://lichess.org/cvtRqBhB/black#47) (played Kf7) |
| 27 | `seed-463` | t # Bxa2 is a direct threat to win a pawn. Rxe7 is not a direct threat, it just exchanges rooks before capturing the pawn with Bxa2. | no | threat | Rxe7 (m), Bxa2 (m) | [If White passes](https://lichess.org/analysis/standard/r3r1k1/4Rpp1/p2B3p/1p6/2b3P1/7P/P1B2P2/6K1_b_-_-_6_31?color=white) · [Game](https://lichess.org/MOeAYG9r/white#60) (played Rc7) |

#### 33. `seed-664`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Ne4 | 1 | 11. Ne4 Ng6 12. Bg5 Nxe5 13. Bxh4 Nxf3+ 14. gxf3 d5 15. Nd2 a5 16. cxb6 axb4 |
| Bb2 | 2 | 11. Bb2 Bxc5 12. bxc5 Rb8 13. Qg3 Qxg3 14. hxg3 h6 15. Rc1 b6 16. cxb6 axb6 |
| Rb1 | 2 | 11. Rb1 f6 12. exf6 Qxf6 13. cxb6 axb6 14. Bb2 Qxf3 15. Nxf3 d6 16. Rc1 Bd7 |
| Qc3 | 2 | 11. Qc3 Nd5 12. Qg3 Qxg3 13. hxg3 Bxc5 14. bxc5 h6 15. f3 b6 16. Kf2 Ke7 |
| cxb6 | 1 | 11. cxb6 Qd4 12. Nb3 Qxe5+ 13. Kd2 cxb6 |
| Qe4 | 1 | 11. Qe4 Qxe4+ 12. Nxe4 f5 13. cxb6 fxe4 14. bxc7 |
| Qg3 | 1 | 11. Qg3 Qd4 12. Qxg7 Rg8 |
| Qd3 | 2 | 11. Qd3 Bxc5 12. bxc5 Rg8 |
| Qb3 | 2 | 11. Qb3 Bxc5 12. bxc5 Rg8 |
| Qe2 | 1 | 11. Qe2 Qd4 12. Rb1 Bxc5 13. bxc5 Qxc5 |
| Nc4 | 1 | 11. Nc4 d5 12. cxb6 dxc4 13. bxc7 |
| Nb3 | 2 | 11. Nb3 Bxc5 12. bxc5 Rg8 |
| Be2 | 1 | 11. Be2 Qd4 12. Nb3 Qxe5 13. cxb6 cxb6 |
| Kd1 | 1 | 11. Kd1 Qd4 12. Ra2 Bxc5 13. bxc5 Qxe5 |
| Ra2 | 2 | 11. Ra2 Bxc5 12. bxc5 Rg8 |
| g4 | 2 | 11. g4 Bxc5 12. bxc5 Rg8 |

#### 25. `anchor-2227134-65-lead4`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Rbc1 | 1 | 30. Rbc1 O-O 31. Rxc4 Qe6 32. Qd3 Kg7 33. Rfc1 Qd7 34. Be3 Qd8 35. Nf3 Nxf3+ |
| Rfc1 | 1 | 30. Rfc1 Qd8 31. Rxc4 O-O 32. Kh1 Kg7 33. Rg1 Ne6 34. Bh3 Bg5 35. Bxe6 Bxd2 |
| a4 | 1 | 30. a4 O-O 31. Rfc1 Qd8 32. Nf3 Ne6 33. Bh3 Bg5 34. Nxg5 Nxg5 35. Bg2 Ne6 |
| Kh1 | 1 | 30. Kh1 O-O 31. Rfc1 Ne6 32. Rxc4 Qd8 33. Rc6 Kg7 34. b5 Bg5 35. Rxd6 Bxd2 |
| Bxg5 | 1 | 30. Bxg5 Bxg5 31. Qxd6 Qb8 |
| Qb5+ | 1 | 30. Qb5+ Kf8 31. Rfc1 Rg8 32. Bxg5 Bxg5 33. Rxc4 |
| Be3 | 1 | 30. Be3 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Rfe1 | 1 | 30. Rfe1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Rfd1 | 1 | 30. Rfd1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Rb2 | 1 | 30. Rb2 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Rbe1 | 1 | 30. Rbe1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Rbd1 | 1 | 30. Rbd1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| Ra1 | 1 | 30. Ra1 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| b5 | 1 | 30. b5 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| f3 | 1 | 30. f3 Rg8 31. Bxg5 Bxg5 32. Qxd6 |
| f4 | 1 | 30. f4 exf4 31. Bxf4 Nh7 32. Bxd6 |

#### 42. `anchor-404989-117`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Kd5 | 8 | 60. Kd5 Kf3 61. Kd4 Kf4 62. b7 Kf3 63. Kd3 Kf4 64. Kc2 Ke5 65. Kb3 Kd4 |
| b7 | 8 | 60. b7 Kd2 61. Kd4 Kc2 62. Kc4 Kd2 63. Kb3 Kd3 64. Kb4 Kc2 65. Ka4 Kc3 |
| Ke4 | 8 | 60. Ke4 Kd2 61. b7 Ke2 62. Kd4 Kf3 63. Kd3 Kf4 64. Kc2 Ke4 65. Kd1 Kd3 |
| Ke6 | 8 | 60. Ke6 Kf2 61. Kd6 Kf3 62. b7 Ke4 63. Kc5 Ke3 64. Kc4 Ke4 65. Kc3 Ke3 |
| Kf6 | 8 | 60. Kf6 Kf3 61. b7 Kg4 62. b8=Q |
| Kd6 | 8 | 60. Kd6 Kf3 61. b7 Kg4 62. b8=Q |
| Kf5 | 8 | 60. Kf5 Kf3 61. b7 Kg3 62. b8=Q+ Kh4 |
| Kf4 | 8 | 60. Kf4 Kd3 61. b7 Kd4 62. b8=Q |
| Kd4 | 8 | 60. Kd4 Kf3 61. b7 Kg4 62. b8=Q |

#### 30. `seed-1432`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Bf4 | 1 | 18. Bf4 b5 19. Bd5 Nb6 20. e6 fxe6 21. Rxe6 Bh4 22. Re8+ Nxd5 23. Qxd5+ Kh8 |
| Bd5 | 2 | 18. Bd5 Nxe5 19. Rxe5 Qxd6 20. Bf4 Bf6 21. Ree1 Qxd5 22. Qxd5 Bxa1 23. Qf3 |
| Bb5 | 1 | 18. Bb5 Nxe5 19. Rxe5 Qxd6 |
| Qg4 | 1 | 18. Qg4 Nxe5 19. Rxe5 Qxd6 |
| Qh3 | 1 | 18. Qh3 Nxe5 19. Rxe5 Qxd6 |
| Qg3 | 2 | 18. Qg3 Nxe5 19. Qxe5 Kh8 |

#### 29. `anchor-268620-47`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Rxe6 | 1 | 25. Rxe6 Rd5 26. Re7 h5 27. gxh6 Kh8 28. Be2 Rxf6 29. Re8+ Kh7 |
| Bxb5 | 1 | 25. Bxb5 Rd5 26. Bc4 Rxg5 27. Rxe6 Kh8 28. g3 Rf5 29. a4 Rxf2 30. Ka2 R8xf6 |
| Re5 | 1 | 25. Re5 Kh8 26. Bxb5 Rb8 |
| c4 | 1 | 25. c4 bxc4 26. Bxc4 Kh8 27. Bxe6 |
| f4 | 1 | 25. f4 Kh8 26. Bxb5 Rb8 |

#### 27. `seed-463`: the forced line of each key move

Line found by the material search (its best defence); material is net at the line's end.

| key move | wins | forced line |
|---|---|---|
| Rxe7 | 1 | 31...Rxe7 32. Bxe7 Bxa2 33. f4 Bc4 34. Bf5 a5 35. Kg2 Re8 36. Bd6 Re2+ 37. Kf3 |
| Bxa2 | 1 | 31...Bxa2 32. Rxe8+ Rxe8 33. Bb4 Rc8 34. Bd3 g6 35. f4 f5 36. Kf2 Be6 37. h4 |

### R4. Threats only the engine test finds

You labelled these threats; with the material test alone they would be graded unclear.

| # | position | your label | asked | verdict now | key now (test) | links |
|---|---|---|---|---|---|---|
| 13 | `anchor-1246791-81` | t # This one is hard to see. Re7 forces black to sacrifice a bishop for a pawn or a rook for a bishop, just to hang on a bit longer. | yes | threat | Re7 (e), Be4+ (e) | [If Black passes](https://lichess.org/analysis/standard/8/R4p2/1pk1bP1p/4P3/2P4r/3BK3/8/8_w_-_-_10_42?color=black) · [Game](https://lichess.org/TEyWZv6b/black#81) (played Bxc4) |
| 16 | `seed-618` | t # Rxg3+ is by far the strongest move and the rook cannot be reasonably recaptured. | yes | threat | Rxg3+ (e) | [If White passes](https://lichess.org/analysis/standard/rn2k1n1/ppp2pp1/3p2q1/2b1p3/2B1P3/3P2Br/PPP2P1P/RN1Q1RK1_b_q_-_1_11?color=white) · [Game](https://lichess.org/4AfuwZby/white#20) (played Kg2) |
| 17 | `anchor-420356-74` | t # Qf3 leaves a knight hanging on d2 out of desperation to defend the position. | yes | threat | Qe5 (e) | [If White passes](https://lichess.org/analysis/standard/4k1r1/1r3p2/4nq1p/1p3B2/8/1Q1p2P1/3N2PK/5R2_b_-_-_1_38?color=white) · [Game](https://lichess.org/XKIvOIdM/white#74) (played Bxd3) |
| 18 | `anchor-2249528-51-lead1` | t # black has to sacrifice the queen to hold on a bit longer | yes | threat | Re6 (e) | [If Black passes](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/3p1B2/6PP/PP4B1/4R1K1_w_-_-_11_26?color=black) · [Game](https://lichess.org/EBmZdUk5/black#49) (played d3+) |
| 19 | `anchor-2249528-51` | t # black has to sacrifice the queen to hold on a bit longer | yes | threat | Re6 (e) | [If Black passes](https://lichess.org/analysis/standard/3r3k/pb4p1/1p3q1p/2bP3Q/5B2/3p2PP/PP4BK/4R3_w_-_-_2_27?color=black) · [Game](https://lichess.org/EBmZdUk5/black#51) (played Qxb2) |
| 20 | `seed-1423` | t # g2 sacrifices a rook (Rxh3) but leads to an inevitable promotion with check. The material gain for black is real. | yes | threat | g2 (e) | [If White passes](https://lichess.org/analysis/standard/1k6/8/8/6K1/8/5Rpr/8/8_b_-_-_1_46?color=white) · [Game](https://lichess.org/x0ewjwaP/white#90) (played Kg4) |

## R5. Review: the candidate key rule (draft D-67)

Your R3 call: the extra key moves are wrong arrows, only the imminent threat counts. The candidate rule drops a forced key move when another key move (1) wins as much material sooner, (2) wins the same piece sooner, or (3) makes the same capture without trading first. Mates and engine-test moves are never dropped. On the labelled sheet it gives your key in all eight multi-move positions (with Qg3 dropped in seed-1432). Over the 879 threat questions it changes 262 keys; none of the positions below is on the sheet above.

"Wins" is the net material of the forced line; "how soon" is how many plies after the move the win is forced (captures played out). Links as in the review above.

Label each: `ok` when the key under the rule is right. Otherwise `keep <move>` for a dropped move that is a threat of its own, `drop <move>` for a kept move that is not, and a comment after `#`.

### R5-A. The refutation of the game mistake leaves the key (all 14)

The first move of the engine's refutation of the move played in the game is a key move now and is dropped by the rule.

### R5.1 `anchor-811233-37`

Black to move, ES 0.39. [If Black passes](https://lichess.org/analysis/standard/r3qrk1/p3p2p/bp3np1/2p1P1Q1/6P1/2NP1N2/PP3P2/2KR3R_w_-_-_1_20?color=black) · [Game](https://lichess.org/vFER1wnP/black#37) (played Nd7; the engine's refutation starts with Qh6, which leaves the key)

Key: 2 moves now, 1 under the rule (exf6).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| exf6 | kept | 2 | at once | 20. exf6 exf6 |  |
| Qh6 | **dropped** | 2 | 3 plies later | 20. Qh6 Rf7 21. exf6 exf6 | exf6: as much, sooner |

Label: ok

### R5.2 `anchor-1108803-58`

White to move, ES 0.68. [If White passes](https://lichess.org/analysis/standard/2r3rk/p3RQp1/5nBp/8/3q1n2/B7/P4PPP/4R1K1_b_-_-_9_30?color=white) · [Game](https://lichess.org/kzUTHB7A/white#58) (played R7e3; the engine's refutation starts with Ng4, which leaves the key)

Key: 2 moves now, 1 under the rule (Rcf8).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rcf8 | kept | 3 | 1 ply later | 30...Rcf8 31. Qb3 Nxg6 |  |
| Ng4 | **dropped** | 2 | 3 plies later | 30...Ng4 31. R7e3 Nxe3 32. fxe3 | Rcf8: as much, sooner |

Label: ok

### R5.3 `anchor-1369436-88`

White to move, ES 0.47. [If White passes](https://lichess.org/analysis/standard/1R6/6p1/7p/4P3/6PP/2k5/1p4K1/1r6_b_-_-_14_45?color=white) · [Game](https://lichess.org/wzbQy3yB/white#88) (played e6; the engine's refutation starts with Re1, which leaves the key)

Key: 3 moves now, 2 under the rule (Rc1, Ra1).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rc1 | kept | 4 | 3 plies later | 45...Rc1 46. Rxb2 Kxb2 47. Kh3 |  |
| Ra1 | kept | 4 | 3 plies later | 45...Ra1 46. Rxb2 Kxb2 47. Kh3 |  |
| Re1 | **dropped** | 4 | 3 plies later | 45...Re1 46. Rc8+ Kd4 47. Rd8+ Ke4 48. Rb8 b1=Q 49. Rxb1 Rxb1 | Rc1: same piece, sooner |

Label: ok # this is a tough one. all these rook moves just get out of the way so the pawn can promote.

### R5.4 `anchor-682490-41`

Black to move, ES 0.39. [If Black passes](https://lichess.org/analysis/standard/2rq1rk1/1p2p2p/1n3b1B/pNpP1p2/P1p5/3n1BPP/1P2QP2/R2R2K1_w_-_-_6_22?color=black) · [Game](https://lichess.org/hJuP4H3V/black#41) (played Rf7; the engine's refutation starts with Qe6+, which leaves the key)

Key: 4 moves now, 1 under the rule (Bxf8).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Bxf8 | kept | 2 | at once | 22. Bxf8 Kxf8 |  |
| Na7 | **dropped** | 1 | 1 ply later | 22. Na7 Bxb2 23. Nxc8 Nxc8 | Bxf8: as much, sooner |
| Qe6+ | **dropped** | 2 | 2 plies later | 22. Qe6+ Rf7 23. Bh5 Ne5 24. Bxf7+ Nxf7 | Bxf8: as much, sooner |
| d6 | **dropped** | 1 | 3 plies later | 22. d6 exd6 23. Bxf8 Qxf8 | Qe6+: as much, sooner |

Label: ok 

### R5.5 `anchor-235806-70`

White to move, ES 0.67. [If White passes](https://lichess.org/analysis/standard/6k1/p7/8/8/6PN/3n3P/1Pr2P2/1R4K1_b_-_-_2_36?color=white) · [Game](https://lichess.org/IqBkevK3/white#70) (played g5; the engine's refutation starts with Nxf2, which leaves the key)

Key: 11 moves now, 3 under the rule (Rxb2, Nxb2, Rxf2).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rxb2 | kept | 1 | at once | 36...Rxb2 |  |
| Nxb2 | kept | 1 | at once | 36...Nxb2 |  |
| Rxf2 | kept | 1 | at once | 36...Rxf2 |  |
| Nxf2 | **dropped** | 2 | 1 ply later | 36...Nxf2 37. Ng6 Nxh3+ 38. Kh1 | Rxf2: same piece, sooner |
| a5 | **dropped** | 1 | 1 ply later | 36...a5 37. Ng6 Nxf2 | Nxf2: same piece, sooner |
| Rd2 | **dropped** | 1 | 1 ply later | 36...Rd2 37. Ng6 Nxf2 | Nxf2: same piece, sooner |
| Nf4 | **dropped** | 1 | 1 ply later | 36...Nf4 37. Kh2 Rxf2+ 38. Kg3 | Nxf2: same piece, sooner |
| Re2 | **dropped** | 1 | 1 ply later | 36...Re2 37. Ng6 Nxf2 | Nxf2: same piece, sooner |
| a6 | **dropped** | 1 | 1 ply later | 36...a6 37. Ng6 Nxf2 | Nxf2: same piece, sooner |
| Kh8 | **dropped** | 1 | 2 plies later | 36...Kh8 37. Ng6+ Kg7 38. Ne7 Nxf2 | Nxf2: as much, sooner |
| Kf8 | **dropped** | 1 | 2 plies later | 36...Kf8 37. Ng6+ Ke8 38. Nh8 Nxf2 | Nxf2: as much, sooner |

Label: keep Nxf2

### R5.6 `anchor-1124641-73`

Black to move, ES 0.51. [If Black passes](https://lichess.org/analysis/standard/8/2r2p1p/R2p1p2/1P1BpPk1/2P3P1/4b2P/8/7K_w_-_-_3_38?color=black) · [Game](https://lichess.org/6qv3KhJW/black#73) (played Rc8; the engine's refutation starts with b6, which leaves the key)

Key: 2 moves now, 1 under the rule (Rxd6).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rxd6 | kept | 1 | at once | 38. Rxd6 |  |
| b6 | **dropped** | 1 | 3 plies later | 38. b6 Rc8 39. Bxf7 Rh8 | Rxd6: as much, sooner |

Label: ok

### R5.7 `anchor-1611917-35`

Black to move, ES 0.66. [If Black passes](https://lichess.org/analysis/standard/2b1r1k1/pr2qppp/2p2n2/1p1pN3/3PnQ1P/PBN5/1PP3P1/4RRK1_w_-_-_3_19?color=black) · [Game](https://lichess.org/RaizTnIS/black#35) (played Nh5; the engine's refutation starts with Nxc6, which leaves the key)

Key: 3 moves now, 2 under the rule (Nxe4, Rxe4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nxe4 | kept | 2 | at once | 19. Nxe4 Nxe4 20. Rxe4 dxe4 21. Bxf7+ Kh8 22. Bxe8 Qxe8 23. Nxc6 |  |
| Rxe4 | kept | 1 | at once | 19. Rxe4 Nxe4 20. Nxe4 |  |
| Nxc6 | **dropped** | 2 | 3 plies later | 19. Nxc6 Qf8 20. Nxd5 Nxd5 21. Bxd5 | Nxe4: as much, sooner |

Label: drop Rxe4

### R5.8 `anchor-959855-52`

White to move, ES 0.56. [If White passes](https://lichess.org/analysis/standard/r6k/pp4pp/3B4/3P4/bP2P1P1/1Rb2n2/P4P1P/3K3R_b_-_-_3_27?color=white) · [Game](https://lichess.org/lJdeEPlf/white#52) (played Kc2; the engine's refutation starts with Rc8, which leaves the key)

Key: 25 moves now, 21 under the rule (Nd4, Nd2, Kg8, Rg8, Re8, Rd8, Ne5, Nh4, Bf6, Be5, Bd4, Bd2, Bb2, Ba1, h6, g6, b6, a6, g5, b5, a5).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nd4 | kept | 2 | 1 ply later | 27...Nd4 28. Be5 Nxb3 29. Bxc3 |  |
| Nd2 | kept | 3 | 1 ply later | 27...Nd2 28. Be7 Bxb3+ 29. axb3 Nxe4 |  |
| Kg8 | kept | 2 | 1 ply later | 27...Kg8 28. Be7 Bxb3+ 29. axb3 |  |
| Rg8 | kept | 2 | 1 ply later | 27...Rg8 28. Be7 Bxb3+ 29. axb3 |  |
| Re8 | kept | 2 | 1 ply later | 27...Re8 28. Ke2 Bxb3 29. axb3 |  |
| Rd8 | kept | 2 | 1 ply later | 27...Rd8 28. Be7 Bxb3+ 29. axb3 |  |
| Ne5 | kept | 2 | 1 ply later | 27...Ne5 28. Bxe5 Bxb3+ 29. axb3 Bxe5 |  |
| Nh4 | kept | 2 | 1 ply later | 27...Nh4 28. Be7 Bxb3+ 29. axb3 |  |
| Bf6 | kept | 2 | 1 ply later | 27...Bf6 28. Bc7 Bxb3+ 29. axb3 |  |
| Be5 | kept | 2 | 1 ply later | 27...Be5 28. Bxe5 Bxb3+ 29. axb3 Nxe5 |  |
| Bd4 | kept | 2 | 1 ply later | 27...Bd4 28. Bc5 Bxb3+ 29. axb3 |  |
| Bd2 | kept | 2 | 1 ply later | 27...Bd2 28. Be7 Bxb3+ 29. axb3 |  |
| Bb2 | kept | 2 | 1 ply later | 27...Bb2 28. Be7 Bxb3+ 29. axb3 |  |
| Ba1 | kept | 2 | 1 ply later | 27...Ba1 28. Be7 Bxb3+ 29. axb3 |  |
| h6 | kept | 2 | 1 ply later | 27...h6 28. Be7 Bxb3+ 29. axb3 |  |
| g6 | kept | 2 | 1 ply later | 27...g6 28. Be7 Bxb3+ 29. axb3 |  |
| b6 | kept | 2 | 1 ply later | 27...b6 28. Be7 Bxb3+ 29. axb3 |  |
| a6 | kept | 2 | 1 ply later | 27...a6 28. Be7 Bxb3+ 29. axb3 |  |
| g5 | kept | 2 | 1 ply later | 27...g5 28. Be7 Bxb3+ 29. axb3 |  |
| b5 | kept | 2 | 1 ply later | 27...b5 28. Be7 Bxb3+ 29. axb3 |  |
| a5 | kept | 2 | 1 ply later | 27...a5 28. bxa5 Bxb3+ 29. axb3 Bxa5 |  |
| Bxb3+ | **dropped** | 3 | 2 plies later | 27...Bxb3+ 28. axb3 Nd2 29. Be7 Nxe4 | Nd4: same piece, sooner |
| Ng5 | **dropped** | 3 | 3 plies later | 27...Ng5 28. Be7 Bxb3+ 29. axb3 Nxe4 | Nd4: same piece, sooner |
| Rc8 | **dropped** | 3 | 3 plies later | 27...Rc8 28. Be7 Re8 29. Bd6 Bxb3+ 30. axb3 Rxe4 | Nd4: same piece, sooner |
| h5 | **dropped** | 2 | 3 plies later | 27...h5 28. gxh5 Nd2 29. Be7 Bxb3+ 30. axb3 Nxe4 | Nd4: as much, sooner |

Label: keep Bxb3+, Nd4, Nd2 # I don't understand why so many moves are kept as threats in this position

### R5.9 `anchor-806537-28`

White to move, ES 0.53. [If White passes](https://lichess.org/analysis/standard/r2k3r/pp2b1pp/3pB3/4p3/3n4/2N5/PPP2PPP/R3R1K1_b_-_-_3_15?color=white) · [Game](https://lichess.org/bFfi8ZOq/white#28) (played Bd5; the engine's refutation starts with Nxc2, which leaves the key)

Key: 2 moves now, 1 under the rule (Nxe6).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nxe6 | kept | 3 | at once | 15...Nxe6 |  |
| Nxc2 | **dropped** | 3 | 1 ply later | 15...Nxc2 16. Bf7 Nxe1 17. Rxe1 | Nxe6: as much, sooner |

Label: keep Nxc2

### R5.10 `anchor-1102775-35`

Black to move, ES 0.70. [If Black passes](https://lichess.org/analysis/standard/r2q1rk1/pp3p1p/3pb1pQ/2pN4/4P3/5N2/PP3nPP/R3R1K1_w_-_-_2_19?color=black) · [Game](https://lichess.org/nAVoeR8Y/black#35) (played Bxd5; the engine's refutation starts with Ng5, which leaves the key)

Key: 2 moves now, 1 under the rule (Kxf2).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Kxf2 | kept | 3 | at once | 19. Kxf2 |  |
| Ng5 | **dropped** | 4 | 3 plies later | 19. Ng5 Nh3+ 20. gxh3 Re8 21. Nxh7 | Kxf2: same piece, sooner |

Label: keep Ng5

### R5.11 `anchor-93275-16`

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/r1b1k1nr/pp3ppp/1qn5/1B1pN3/1bpP4/2N1B3/PPP2PPP/R2QK2R_b_KQkq_-_3_9?color=white) · [Game](https://lichess.org/fjUgNZZz/white#16) (played a3; the engine's refutation starts with Bxc3+, which leaves the key)

Key: 2 moves now, 1 under the rule (Qxb5).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Qxb5 | kept | 3 | at once | 9...Qxb5 |  |
| Bxc3+ | **dropped** | 3 | at once | 9...Bxc3+ 10. bxc3 Qxb5 | Qxb5: same capture, after a trade |

Label: keep Bxc3+ # it's a valid capture-the-defender tactic

### R5.12 `anchor-957230-22`

White to move, ES 0.55. [If White passes](https://lichess.org/analysis/standard/r2qkb1r/1p1npppb/p2p1n1p/7P/2BQP1P1/2N2N2/PPP2P2/R1B1K2R_b_KQkq_-_3_12?color=white) · [Game](https://lichess.org/lydrE4og/white#22) (played Bf4; the engine's refutation starts with e5, which leaves the key)

Key: 2 moves now, 1 under the rule (Nxg4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nxg4 | kept | 1 | at once | 12...Nxg4 |  |
| e5 | **dropped** | 1 | 1 ply later | 12...e5 13. Qe3 Nxg4 | Nxg4: as much, sooner |

Label: ok

### R5.13 `anchor-1596259-30`

White to move, ES 0.68. [If White passes](https://lichess.org/analysis/standard/r5k1/p1p1qp1p/b1p3p1/2bpP3/8/1B4Q1/PPP3PP/RN2KR2_b_-_-_3_16?color=white) · [Game](https://lichess.org/LC845LQk/white#30) (played Rf6; the engine's refutation starts with Bd4, which leaves the key)

Key: 3 moves now, 1 under the rule (Bb4+).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Bb4+ | kept | 2 | at once | 16...Bb4+ 17. Kf2 Bxf1 18. Kxf1 |  |
| Bd4 | **dropped** | 3 | 3 plies later | 16...Bd4 17. Ba4 Bxf1 18. Kxf1 Bxe5 | Bxf1: same piece, sooner |
| Bxf1 | **dropped** | 3 | 3 plies later | 16...Bxf1 17. Kxf1 Bd4 18. Qg4 Bxe5 | Bb4+: same piece, sooner |

Label: drop Bb4+, keep Bd4 and Bxf1 # Bb4+ can simply be blocked with Nc3 (Kf2 is a big blunder)

### R5.14 `anchor-1915286-21`

Black to move, ES 0.59. [If Black passes](https://lichess.org/analysis/standard/r3k2r/ppp1pp1p/2n3p1/1B2bb2/4n3/4BN2/PPP2PPP/R2N1RK1_w_kq_-_2_12?color=black) · [Game](https://lichess.org/v60R3kGf/black#21) (played O-O; the engine's refutation starts with Bxc6+, which leaves the key)

Key: 2 moves now, 1 under the rule (Nxe5).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nxe5 | kept | 3 | at once | 12. Nxe5 |  |
| Bxc6+ | **dropped** | 3 | at once | 12. Bxc6+ bxc6 13. Nxe5 | Nxe5: same capture, after a trade |

Label: keep Bxc6+ # it's a valid capture-the-defender tactic

### R5-B. Ten more changed keys (random, by clause)

Three where a trade-first move is dropped, three where the same piece is won sooner, four where a move one ply slower is dropped.

### R5.15 `seed-1099`

White to move, ES 0.34. [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/5pbp/3p2p1/p2Ppn2/1pP2P2/4B3/PPN1B1PP/2RQ1RK1_b_-_-_2_17?color=white) · [Game](https://lichess.org/y3h0BHvi/white#32) (played b3)

Key: 6 moves now, 1 under the rule (exf4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| exf4 | kept | 1 | at once | 17...exf4 |  |
| Nxe3 | **dropped** | 1 | at once | 17...Nxe3 18. Nxe3 exf4 | exf4: same capture, after a trade |
| Qe7 | **dropped** | 1 | 3 plies later | 17...Qe7 18. fxe5 Bxe5 19. Bb6 Bxb2 | Nxe3: as much, sooner |
| Re8 | **dropped** | 1 | 3 plies later | 17...Re8 18. fxe5 Bxe5 19. Bf4 Bxb2 | Nxe3: as much, sooner |
| Qe8 | **dropped** | 1 | 3 plies later | 17...Qe8 18. fxe5 Bxe5 19. Bb6 Bxb2 | Nxe3: as much, sooner |
| Qf6 | **dropped** | 1 | 3 plies later | 17...Qf6 18. fxe5 Qxe5 19. Bb6 Qxb2 | Nxe3: as much, sooner |

Label: keep Nxe3, drop exf4 # exf4 is a blunder

### R5.16 `anchor-1905525-19-lead5`

Black to move, ES 0.43. [If Black passes](https://lichess.org/analysis/standard/rnbqk1nr/pppp1pp1/7p/2b5/2BpP3/2P2N2/PP3PPP/RNBQK2R_w_KQkq_-_1_6?color=black) · [Game](https://lichess.org/7Rvz6VRE/black#9) (played Qe7)

Key: 4 moves now, 2 under the rule (cxd4, Nxd4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| cxd4 | kept | 1 | at once | 6. cxd4 |  |
| Nxd4 | kept | 1 | at once | 6. Nxd4 |  |
| Ne5 | **dropped** | 1 | 1 ply later | 6. Ne5 dxc3 7. Bxf7+ Kf8 8. Bxg8 Kxg8 9. bxc3 | b4: same capture, after a trade |
| b4 | **dropped** | 1 | 1 ply later | 6. b4 Bf8 7. Nxd4 | cxd4: as much, sooner |

Label: ok

### R5.17 `anchor-1605348-29-lead4`

Black to move, ES 0.58. [If Black passes](https://lichess.org/analysis/standard/r1b1k1nr/pp2bppp/n2p4/1Np5/2B5/8/PPP2PPP/RNB2RK1_w_kq_-_2_12?color=black) · [Game](https://lichess.org/3g4115XY/black#21) (played Bd7)

Key: 3 moves now, 1 under the rule (Bf4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Bf4 | kept | 1 | 2 plies later | 12. Bf4 Nh6 13. Nxd6+ Bxd6 14. Bxd6 |  |
| Rd1 | **dropped** | 1 | 2 plies later | 12. Rd1 Nh6 13. Bxh6 gxh6 14. Nxd6+ Bxd6 15. Rxd6 | Bf4: same capture, after a trade |
| Re1 | **dropped** | 1 | 3 plies later | 12. Re1 Kf8 13. Bf4 Nh6 14. Nxd6 | Bf4: as much, sooner |

Label: ok # I'm tempted to drop Bf4 as a threat, too

### R5.18 `anchor-2759622-80-lead1`

White to move, ES 0.51. [If White passes](https://lichess.org/analysis/standard/r7/8/b4kp1/7p/P2R4/6P1/5r1P/R1BK4_b_-_-_1_40?color=white) · [Game](https://lichess.org/j1QpaLzu/white#78) (played h4)

Key: 2 moves now, 1 under the rule (Rxh2).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rxh2 | kept | 1 | at once | 40...Rxh2 |  |
| Be2+ | **dropped** | 1 | at once | 40...Be2+ 41. Kd2 Rxh2 | Rxh2: same piece, sooner |

Label: ok

### R5.19 `anchor-93350-38`

White to move, ES 0.69. [If White passes](https://lichess.org/analysis/standard/q4rk1/3nnppp/3Bp3/1P2P3/5PP1/1pQ5/7P/4KBNR_b_K_-_1_20?color=white) · [Game](https://lichess.org/jNNlGk3f/white#38) (played Qxb3)

Key: 4 moves now, 2 under the rule (Rc8, Qxh1).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rc8 | kept | (engine test) |  | 20...Rc8 21. Qxb3 Qxh1 22. Qg3 Qe4+ 23. Kf2 |  |
| Qxh1 | kept | 3 | at once | 20...Qxh1 21. Bxe7 Qxg1 22. Bxf8 Kxf8 |  |
| Qe4+ | **dropped** | 2 | at once | 20...Qe4+ 21. Ne2 Qxh1 22. Bxe7 | Qxh1: same piece, sooner |
| b2 | **dropped** | 2 | 1 ply later | 20...b2 21. Qxb2 Qxh1 22. Bxe7 Qxg1 23. Bxf8 Kxf8 | Qxh1: as much, sooner |

Label: ok

### R5.20 `anchor-1618916-20`

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/rnbqr1k1/ppp2pbp/6p1/3p4/2BPN3/5Q2/PPP2PPP/2KR2NR_b_-_-_1_11?color=white) · [Game](https://lichess.org/YSbaHubq/white#20) (played Bb3)

Key: 3 moves now, 2 under the rule (Rxe4, dxc4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| dxc4 | kept | 3 | at once | 11...dxc4 |  |
| Rxe4 | kept | 4 | 3 plies later | 11...Rxe4 12. Bd3 Rxd4 13. Qg3 |  |
| Bh6+ | **dropped** | 3 | at once | 11...Bh6+ 12. Kb1 dxc4 | dxc4: same piece, sooner |

Label: ok

### R5.21 `anchor-1608136-54-lead2`

White to move, ES 0.43. [If White passes](https://lichess.org/analysis/standard/1r3bk1/1b2q2p/1Q1p2p1/4pp2/1RP1P3/4PN2/6PP/rB1R2K1_b_-_-_1_26?color=white) · [Game](https://lichess.org/I29UgpG7/white#50) (played c5)

Key: 6 moves now, 1 under the rule (fxe4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| fxe4 | kept | 1 | at once | 26...fxe4 |  |
| Raa8 | **dropped** | 1 | 1 ply later | 26...Raa8 27. Qb5 fxe4 | fxe4: as much, sooner |
| Kg7 | **dropped** | 1 | 3 plies later | 26...Kg7 27. Qb5 fxe4 28. Nd2 | Raa8: as much, sooner |
| Kh8 | **dropped** | 1 | 3 plies later | 26...Kh8 27. exf5 Bxf3 28. Qxb8 Bxd1 29. fxg6 | Raa8: as much, sooner |
| Ra3 | **dropped** | 1 | 3 plies later | 26...Ra3 27. Qb5 Rxe3 28. Qb6 | Raa8: as much, sooner |
| g5 | **dropped** | 1 | 3 plies later | 26...g5 27. Qb5 fxe4 28. Rb2 | Raa8: as much, sooner |

Label: ok

### R5.22 `anchor-1893116-54-lead1`

White to move, ES 0.54. [If White passes](https://lichess.org/analysis/standard/2N2rk1/p2p1ppp/b7/3P4/1p6/1P1N4/P1n2PPP/R5K1_b_-_-_2_27?color=white) · [Game](https://lichess.org/H9cIkz6n/white#52) (played Ne7+)

Key: 9 moves now, 4 under the rule (Rxc8, Nxa1, Bxc8, Bxd3).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rxc8 | kept | 3 | at once | 27...Rxc8 |  |
| Nxa1 | kept | 4 | at once | 27...Nxa1 |  |
| Bxc8 | kept | 3 | at once | 27...Bxc8 |  |
| Bxd3 | kept | 3 | at once | 27...Bxd3 |  |
| Re8 | **dropped** | 3 | 1 ply later | 27...Re8 28. Nxa7 Nxa1 29. Nxb4 | Rxc8: as much, sooner |
| Kh8 | **dropped** | 3 | 1 ply later | 27...Kh8 28. Nxa7 Nxa1 29. Nxb4 | Rxc8: as much, sooner |
| Rd8 | **dropped** | 3 | 2 plies later | 27...Rd8 28. Nxa7 Nxa1 29. Nxb4 | Rxc8: as much, sooner |
| f6 | **dropped** | 3 | 2 plies later | 27...f6 28. Nxa7 Nxa1 29. Nxb4 | Rxc8: as much, sooner |
| f5 | **dropped** | 3 | 2 plies later | 27...f5 28. Nxa7 Nxa1 29. Nxb4 | Rxc8: as much, sooner |

Label: ok

### R5.23 `anchor-553072-65-lead1`

Black to move, ES 0.74. [If Black passes](https://lichess.org/analysis/standard/3r2k1/2p4p/b2p4/2pP1NP1/p2b1P2/r6P/2B3K1/1R1R4_w_-_-_3_33?color=black) · [Game](https://lichess.org/b9nLiu4e/black#63) (played Ra2)

Key: 3 moves now, 1 under the rule (Nxd4).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Nxd4 | kept | 1 | at once | 33. Nxd4 cxd4 34. Rxd4 |  |
| Nh6+ | **dropped** | 1 | 1 ply later | 33. Nh6+ Kf8 34. Bxh7 | Nxd4: as much, sooner |
| Ne7+ | **dropped** | 1 | 2 plies later | 33. Ne7+ Kh8 34. Nc6 Rg8 35. Nxd4 cxd4 36. Rxd4 | Nxd4: as much, sooner |

Label: ok

### R5.24 `anchor-116514-70`

White to move, ES 0.65. [If White passes](https://lichess.org/analysis/standard/6k1/2pB1p2/6pp/1R1Pp3/4P2B/6PK/2r4P/6b1_b_-_-_3_36?color=white) · [Game](https://lichess.org/rstcFk2R/white#70) (played Bf6)

Key: 10 moves now, 1 under the rule (Rxh2+).

| key move | under the rule | wins | how soon | forced line | dropped because |
|---|---|---|---|---|---|
| Rxh2+ | kept | 1 | at once | 36...Rxh2+ 37. Kg4 |  |
| Kh7 | **dropped** | 1 | 1 ply later | 36...Kh7 37. Be8 Rxh2+ 38. Kg4 | Rxh2+: as much, sooner |
| Kg7 | **dropped** | 1 | 1 ply later | 36...Kg7 37. Be8 Bxh2 | Rxh2+: as much, sooner |
| g5 | **dropped** | 1 | 2 plies later | 36...g5 37. Rb8+ Kg7 38. Rb1 Bxh2 | Rxh2+: as much, sooner |
| Kf8 | **dropped** | 1 | 2 plies later | 36...Kf8 37. Bc8 Bxh2 | Rxh2+: as much, sooner |
| Rf2 | **dropped** | 1 | 2 plies later | 36...Rf2 37. Be8 Bxh2 | Rxh2+: as much, sooner |
| Re2 | **dropped** | 1 | 2 plies later | 36...Re2 37. Be8 Bxh2 | Rxh2+: as much, sooner |
| Rd2 | **dropped** | 1 | 2 plies later | 36...Rd2 37. Be8 Bxh2 | Rxh2+: as much, sooner |
| Ra2 | **dropped** | 1 | 2 plies later | 36...Ra2 37. Be8 Bxh2 | Rxh2+: as much, sooner |
| h5 | **dropped** | 1 | 2 plies later | 36...h5 37. Rb8+ Kh7 38. g4 hxg4+ 39. Kxg4 Bxh2 | Rxh2+: as much, sooner |

Label: ok

## R6. Outcome of R5 (2026-12-07)

The candidate rule matched 15 of the 24 labels and was replaced by D-67 as decided in `CONTEXT.md`: a forced win leaves the key when another one wins as much sooner (never behind at any depth) or takes the same pieces sooner; a mate and a move that passes the engine test on its own never leave; no trade clause. It matches 18 of 24. The six that differ, with the reason in D-67: R5.6 (b6 stays), R5.7 (Rxe4 stays), R5.8 (the key is Bxb3+ alone), R5.9 (Nxc2 leaves), R5.15 (exf4 stays), R5.17 (Rd1 stays).
