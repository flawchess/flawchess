# Rule round 10: spot-check

Labelled by the owner on 2026-12-30: 15 of 24, of which 14 `ok` and 1 `wrong` (number 2). What followed:

- **2, Rd3:** the rule was wrong. A doubtful pawn win now stays in the key when it costs the player clearly more than
  every threat left beside it (`HELD_STAYS_ES_MARGIN`). The key is Rd3, Nd3 again.
- **12, Bxe2:** the first version of that fix put it back for a difference of 0.001. The margin keeps it out, as
  labelled.
- 11 and 17 to 24 have no label. The texts below show the grading at the time of labelling.

Threat Check positions from the live pool whose grading changes. Write `ok` or `wrong` after **Label**, with a
comment if you like. Lines start with the opponent's move after the pass.

## A. Moves that leave the key, unsure

The grader's check says a good defence holds the pawn. A deeper check disagrees, so these are the likely mistakes.

### 1. `w3622q2`, a6

Black passes. [After the pass](https://flawchess.com/analysis?fen=r2bRnk1%2Fpb1q1p2%2F3p2p1%2FP1p3Pp%2F5B1P%2F5PN1%2F5K2%2F3QR3%20w%20-%20-%208%2039&orientation=black)

- Key before: Qxd6, a6, Bxd6. Key now: Qxd6, Bxd6. **a6** leaves the key.
- Engine line: a6 Bc6 Bxd6 Ba5 R1e7 Rxe8 Rxd7 Nxd7 Ne4 Bb6
- Deeper check, best defence: a6 Bc6 Bxd6

**Label:** ok

### 2. `w4644q2`, Rd3

White passes. [After the pass](https://flawchess.com/analysis?fen=2kr3r%2Fp1p4p%2F1p4p1%2F2n1P3%2FP7%2F1qN1Q3%2F5PPP%2F2R2RK1%20b%20-%20-%202%2024&orientation=white)

- Key before: Rd3, Nd3. Key now: Nd3. **Rd3** leaves the key.
- Engine line: Rd3 Qe1 Qb4 f4 Rf8 h3 Kb8
- Deeper check, best defence: Rd3 Qe1 Qc4 Ne2 Qxa4 Ra1 Ra3 Rd1 Qe4

**Label:** wrong: Rd3 is shown as the best move (-1.7), while Nd3 isn't even in the top 4 moves

### 3. `w4118q1`, Nxc4

White passes. [After the pass](https://flawchess.com/analysis?fen=r1b1k2r%2Fpp2ppbp%2F1q1p2p1%2F3Pn3%2F2B5%2F5N2%2FPP2QPPP%2FR1BR2K1%20b%20kq%20-%202%2012&orientation=white)

- Key before: Nxc4. Key now: No clear threat, both answers count (Nxc4). **Nxc4** leaves the key.
- Engine line: Nxc4 Qxc4 O-O Qh4 Re8 Re1 Bf5 h3 Qa5 Rxe7
- Deeper check, best defence: Nxc4 Qxc4 O-O Be3 Qxb2 Bd4 Bxd4 Nxd4 Qa3

**Label:** ok

### 4. `w3365q5`, g4

Black passes. [After the pass](https://flawchess.com/analysis?fen=r2qr1k1%2F1pp2ppp%2Fp1n1pb2%2F3p2Bn%2F3P3P%2FP1N1PN2%2F1PP1QPP1%2FR3K2R%20w%20KQ%20-%203%2014&orientation=black)

- Key before: g4. Key now: No clear threat, both answers count (g4). **g4** leaves the key.
- Engine line: g4 h6 O-O-O Rb8 Bxf6 Nxf6 g5 Ng4 Nh2 Nxh2
- Deeper check, best defence: g4 h6 O-O-O Qe7 Qd3 b5 Rdg1 b4 axb4

**Label:** ok

### 5. `w4328q2`, a4

Black passes. [After the pass](https://flawchess.com/analysis?fen=r5k1%2Fppp1qp1p%2F5np1%2F1r3b2%2F2N5%2F1PQ1P1P1%2FP4PBP%2FR2R2K1%20w%20-%20-%208%2019&orientation=black)

- Key before: a4. Key now: No clear threat, both answers count (a4). **a4** leaves the key.
- Engine line: a4 Rb4 Nd6 a5 Nxf5 gxf5 Rd4 Rd8 Rxd8+ Qxd8
- Deeper check, best defence: a4 Rb4 Nd6 a5 Bxb7 Rxb7 Nxb7 Ne4 Qc6

**Label:** ok, although it looks like white is winning an exchange deeper in the line 

### 6. `w4980q2`, cxd4

Black passes. [After the pass](https://flawchess.com/analysis?fen=r4rk1%2F1p1b1pp1%2Fpq1bpn1p%2F2p5%2F3p4%2FP1PP1QNP%2FBP1B1PP1%2F1R2R1K1%20w%20-%20-%201%2019&orientation=black)

- Key before: cxd4. Key now: No clear threat, both answers count (cxd4). **cxd4** leaves the key.
- Engine line: cxd4 Bc6 Ne4 Nxe4 dxe4 cxd4 Qg4 Kh7 e5 Be7
- Deeper check, best defence: cxd4 Bc6

**Label:** ok

### 7. `w4539q1`, Rg3+

White passes. [After the pass](https://flawchess.com/analysis?fen=8%2F5nk1%2F5pp1%2F8%2F1p3PPP%2F1B1r4%2FPP6%2F5RK1%20b%20-%20-%206%2037&orientation=white)

- Key before: Rg3+. Key now: No clear threat, both answers count (Rg3+, Rh3). **Rg3+** leaves the key.
- Engine line: Rg3+ Kh2 Re3 Rd1 Re2+ Kg3 Nh6 Rd7+ Kh8 Rd8+
- Deeper check, best defence: Rg3+ Kh2 Re3 Rd1 Re2+ Kg3 Nh6 Rd7+ Kf8

**Label:** ok

### 8. `w5111q4`, Nxd6

Black passes. [After the pass](https://flawchess.com/analysis?fen=1rr3k1%2Fp4ppp%2F3pp3%2FP1nq4%2F2R1NP2%2F3P2P1%2F2Q2P1P%2F2R3K1%20w%20-%20-%202%2028&orientation=black)

- Key before: d4, Nxd6, Nxc5. Key now: d4, Nxc5. **Nxd6** leaves the key.
- Engine line: Nxd6 Qxd6 d4 g6 dxc5 Qc7 c6 Qxa5 c7 Rb7
- Deeper check, best defence: Nxd6 Qxd6 d4 h6 dxc5 Qc6 Rb1 Rd8 Rxb8

**Label:** ok

## B. Moves that leave the key, random sample

Both checks say a good defence holds the pawn.

### 9. `w4589q2`, Nc4

Black passes. [After the pass](https://flawchess.com/analysis?fen=3r2k1%2F1p4p1%2F2p4p%2Fp3pP2%2F6P1%2F2P1QPKP%2F3N4%2Fq2b3R%20w%20-%20-%201%2033&orientation=black)

- Key before: Qxe5, Nc4. Key now: Qxe5. **Nc4** leaves the key.
- Engine line: Nc4 Qa2 Qb6 Rd3 Nxe5 Qe2 Nxd3 Qxf3+ Kh4 Qxh1
- Deeper check, best defence: Nc4 Qa2 Nxe5 Qd5 Re1 a4 f6 gxf6 Ng6

**Label:** ok

### 10. `w3078q4`, axb5

Black passes. [After the pass](https://flawchess.com/analysis?fen=r1r3k1%2F5pp1%2F1q2bn1p%2Fpp1p4%2FP2p1B2%2F1B1P1Q1P%2F1PP2PP1%2FR3R1K1%20w%20-%20-%201%2021&orientation=black)

- Key before: axb5, Bxh6. Key now: No clear threat, both answers count (axb5, Bxh6). **axb5** leaves the key.
- Engine line: axb5 Qxb5 Ba4 Qxb2 Bxh6 Ra6 Qg3 Nh5 Qh4 gxh6
- Deeper check, best defence: axb5 Qxb5 Ba4 Qxb2 Bxh6 Ra6 Qg3 Nh5 Qe5

**Label:** ok

### 11. `w2964q1`, bxa4

Black passes. [After the pass](https://flawchess.com/analysis?fen=rn1q1rk1%2F5pbp%2F2ppbnp1%2F1p1P4%2Fp3P3%2F1P3NP1%2FPB2NPBP%2F1R1Q1RK1%20w%20-%20-%201%2016&orientation=black)

- Key before: dxe6, bxa4. Key now: dxe6. **bxa4** leaves the key.
- Engine line: bxa4 cxd5 Nfd4 Bg4 axb5 dxe4 a4 Re8 h3 Bc8
- Deeper check, best defence: bxa4 cxd5 Nfd4 Bg4 axb5 dxe4 a4 h5 h3

**Label:** 

### 12. `w4292q3`, Bxe2

White passes. [After the pass](https://flawchess.com/analysis?fen=r3r1k1%2Fppp2p1p%2F1n1pq1p1%2F6P1%2F2b1PP2%2F2N1Q2P%2FPPP1B3%2F2KR1R2%20b%20-%20-%202%2018&orientation=white)

- Key before: Bxe2, Bxa2. Key now: Bxa2. **Bxe2** leaves the key.
- Engine line: Bxe2 Qxe2 Rad8 Kb1 c6 Qf2 Qe7 Rd3 Rf8 h4
- Deeper check, best defence: Bxe2 Qxe2

**Label:** ok

### 13. `w4325q2`, Nd2

Black passes. [After the pass](https://flawchess.com/analysis?fen=r1b2rk1%2Fp1q2pp1%2F7p%2FR7%2F2p3n1%2F5NP1%2F2P1BP1P%2FQ4RK1%20w%20-%20-%202%2024&orientation=black)

- Key before: Nh4, Nd2, Nd4, Qc3, Ne1. Key now: Nh4, Nd4, Ne1. **Nd2** leaves the key.
- Engine line: Nd2 Nf6 Rb1 Re8 Bf3 Rb8 Rxb8 Qxb8
- Deeper check, best defence: Nd2 Nf6 Bf3 Bh3 Rd1 Rae8 Rxa7 Qc8 Qc3

**Label:** ok

### 14. `w4763q2`, Qd3+

White passes. [After the pass](https://flawchess.com/analysis?fen=1knr1b1r%2Fp4ppp%2F1pRp4%2F3Pp3%2FQB2P3%2FPN3q2%2F5P1P%2FR4K2%20b%20-%20-%201%2024&orientation=white)

- Key before: Qh1+, Qd3+. Key now: Qh1+. **Qd3+** leaves the key.
- Engine line: Qd3+ Kg1 Be7 Rac1 Bh4 Be1 h5 Nd2 Rh6 Nf1
- Deeper check, best defence: Qd3+ Kg1

**Label:** ok

### 15. `w2934q1`, Bxf6

Black passes. [After the pass](https://flawchess.com/analysis?fen=rnb1r1k1%2Fppq2ppp%2F5n2%2Fb1pp2B1%2F8%2FP1NP1N1P%2F1PP1BPP1%2FR2QR1K1%20w%20-%20-%203%2013&orientation=black)

- Key before: Bxf6. Key now: No clear threat, both answers count (Bxf6). **Bxf6** leaves the key.
- Engine line: Bxf6 gxf6 b4 cxb4 Nxd5 Qd6 axb4 Bxb4 Nxb4 Qxb4
- Deeper check, best defence: Bxf6 gxf6 b4 cxb4 Nxd5 Qd6 axb4 Bxb4 Nxb4

**Label:** ok

### 16. `w4609q1`, fxe6

Black passes. [After the pass](https://flawchess.com/analysis?fen=r2q1rk1%2F1b3p1p%2F1p2p1pP%2Fp2pPP2%2F3p2P1%2FP2Q4%2F1PP5%2FR3K2R%20w%20KQ%20-%201%2023&orientation=black)

- Key before: fxg6, fxe6. Key now: No clear threat, both answers count (fxg6, fxe6). **fxe6** leaves the key.
- Engine line: fxe6 Qg5 e7 Qxe5+ Kf2 Qxe7 Qxd4 Qc5 c3 Rfe8
- Deeper check, best defence: fxe6 Qg5 e7 Qxe5+ Kf2 Qxe7 Qxd4 Qc5 c3

**Label:** ok

## C. Arrows that now earn a point, random sample

A win outside the key, about as strong as the key.

### 17. `w3052q3`, Nxd4

Black passes. [After the pass](https://flawchess.com/analysis?fen=r1bqr1k1%2F1p1nbppp%2Fp1nNp3%2F4P3%2F3p4%2F1P1B1N2%2FPBP2PPP%2FR2QR1K1%20w%20-%20-%205%2015&orientation=black)

- Key: Nxe8 (unchanged). An arrow on **Nxd4** now earns 1 point instead of ending the sequence.
- Engine line: Nxd4 Bxd6 Nxc6 bxc6 exd6 Nf8 Qd2 f6 h3 a5

**Label:** 

### 18. `w4089q4`, Bxd5

White passes. [After the pass](https://flawchess.com/analysis?fen=2r2rk1%2FpbpR1ppp%2F8%2F2pNn3%2F2B1P3%2F5P2%2FPPP3PP%2F5RK1%20b%20-%20-%206%2017&orientation=white)

- Key: Nxd7 (unchanged). An arrow on **Bxd5** now earns 1 point instead of ending the sequence.
- Engine line: Bxd5 Rxd5 Nxc4 Rb1 Nd6 Rxc5 f5 e5 Nb7 Rc6

**Label:** 

### 19. `w2744q1`, Bxc4

White passes. [After the pass](https://flawchess.com/analysis?fen=2kr1b1r%2Fp1p2ppp%2Fb1p2q2%2F8%2F2N1p3%2F1P6%2FP1PP1PPP%2FR1BQ1RK1%20b%20-%20-%202%2011&orientation=white)

- Key: Qxa1 (unchanged). An arrow on **Bxc4** now earns 1 point instead of ending the sequence.
- Engine line: Bxc4 Bb2 Qxb2 bxc4 Qe5 d4 exd3 cxd3 Bc5 Rb1

**Label:** 

### 20. `w4686q3`, Nxd4

Black passes. [After the pass](https://flawchess.com/analysis?fen=rn1q1rk1%2FpB3ppp%2F3bbn2%2F4p3%2F3p4%2F1P2P1PP%2FPB1PNP2%2FRN1Q1RK1%20w%20-%20-%201%2012&orientation=black)

- Key: Bxa8 (unchanged). An arrow on **Nxd4** now earns 1 point instead of ending the sequence.
- Engine line: Nxd4 exd4 Bxa8 Qd7 Bg2 Nc6 Na3 Bxh3 Nc4 Bxg2

**Label:** 

### 21. `w3329q4`, Bxe5

Black passes. [After the pass](https://flawchess.com/analysis?fen=r3k2r%2F2p1qp2%2Fp2p3p%2F1pbPp3%2F2b5%2FPPP2NB1%2FQ4PP1%2FR3R1K1%20w%20kq%20-%201%2021&orientation=black)

- Key: bxc4 (unchanged). An arrow on **Bxe5** now earns 1 point instead of ending the sequence.
- Engine line: Bxe5 dxe5 Rxe5 Qxe5 Nxe5 Bxd5 c4 bxc4 bxc4 Bxg2

**Label:** 

### 22. `w5113q5`, Bxc6

Black passes. [After the pass](https://flawchess.com/analysis?fen=1r6%2F1b1n1k2%2Fp1n1N2p%2F1p3N2%2F6P1%2F1P3B1P%2F8%2F4R1K1%20w%20-%20-%205%2036&orientation=black)

- Key: Nd6+ (unchanged). An arrow on **Bxc6** now earns 1 point instead of ending the sequence.
- Engine line: Bxc6 Bxc6 Ned4 Rb6 Re7+ Kf6 Re6+ Kg5 Nxc6 Nc5

**Label:** 

### 23. `w4115q1`, Nxg5

White passes. [After the pass](https://flawchess.com/analysis?fen=r3kr2%2Fppp1nq1n%2F3pQ3%2F2b1pNB1%2F4P2P%2F3P4%2FPPP2PP1%2FR4RK1%20b%20q%20-%206%2018&orientation=white)

- Key: Qxe6 (unchanged). An arrow on **Nxg5** now earns 1 point instead of ending the sequence.
- Engine line: Nxg5 Qxe7+ Qxe7 Nxe7 Nf3+ gxf3 Kxe7 Kg2 Rf4 Rg1

**Label:** 

### 24. `w3364q1`, Bxf3

White passes. [After the pass](https://flawchess.com/analysis?fen=r3kb1r%2Fppp2ppp%2F5q2%2F3p4%2F1n1Pn1b1%2F2NQBN2%2FPPP1BPPP%2FR3K2R%20b%20KQkq%20-%203%2010&orientation=white)

- Key: Nxd3+ (unchanged). An arrow on **Bxf3** now earns 1 point instead of ending the sequence.
- Engine line: Bxf3 Qd1 Bxe2 Qxe2 Be7 Nxe4 dxe4 O-O-O O-O d5

**Label:** 
