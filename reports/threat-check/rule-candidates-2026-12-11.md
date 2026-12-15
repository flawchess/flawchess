# Threat Check: rule candidates from the overlay review, round 3 (2026-12-11)

Three positions from the threat-arrow review (`.planning/phases/273-threat-check-mvp/overlay-review.md`,
examples 13 to 15) gave one bug and two rule candidates. The bug fix is in the registry. The two
candidates are switches on `GraderRules`, off in the registry when measured here against the owner's earlier
labels and the recorded questions. `uv run python scripts/threat_check/measure_rules.py` prints the
tables, `--sheet "<variant>"` the sheets below.

| # | what | switch | from example |
|---|---|---|---|
| fix | The engine's lines are those of one finished iteration, and a lost line no longer sets the stand-out baseline to zero | none (a bug fix) | 14: e4, Qc1, Rc1 shown |
| T | A win that starts with a capture and then takes what another win takes sooner is a delay of it, unless the piece it took first guarded that target | `trade_first_delay` | 15: Bxg1 next to dxe4 |
| C | A win only the material search found is confirmed one step deeper: from the end of its line the defender must not force the material back | `confirm_search_wins` | 13: Nxf6+ |

**Update, same day: both candidates are in the registry (D-72)**, on the owner's word and without
labels on the sheets below. C went in with one exemption: a win whose engine line costs the player
THREAT_ES_DROP is not looked at (`confirm_spares_engine_lines`). Without it C undid D-70's guard at
`seed-1109`, where the search's own line for Bxe4 ends in a greedy capture that is won back while
Bxe4 is the engine's first line by a wide margin. Entries C1 (`seed-378`), C4 (`seed-1109`) and C6
(`anchor-807474-26`) therefore do not change; the other four do. Against the rules before D-72: 19
keys change (19 moves leave, 2 join), one question from threat to none; named keys 6 of 7, R5 16 of
24, first-sheet verdicts 28 of 43. The tables and sheets below are the candidates as first measured.

## Result

**The bug fix.** A MultiPV search stopped by its node limit returned one root move twice in 130 of the
1,740 recorded questions (7.5%). Three distinct lines were left, and the grader measured them against
nothing. With the fix 14 recorded questions go from threat to unclear and one key loses a move; no label
changes (R5 16 of 24, named keys 5 of 7, first-sheet verdicts 28 of 43, as before).

| | threat | unclear | none | anchor reply in key |
|---|---|---|---|---|
| registry before the fix (D-70) | 931 | 132 | 677 | 86 |
| registry now | 917 | 146 | 677 | 85 |

Live, on the review's position (game 3257851, ply 46, the two searches at once as the overlay runs
them): before the fix 5 of 60 searches held a duplicate and drew three arrows; after it 60 of 60 give
"unclear" and draw nothing.

**The two candidates** (changes are against the registry with the fix):

| variant | threat | unclear | none | verdict changes | keys changed | moves out | moves in | R5 keys | named keys | first-sheet verdicts |
|---|---|---|---|---|---|---|---|---|---|---|
| registry | 917 | 146 | 677 | - | 0 | 0 | 0 | 16 of 24 | 5 of 7 | 28 of 43 |
| T trade first is a delay | 917 | 146 | 677 | - | 16 | 16 | 1 | 16 of 24 | 6 of 7 | 28 of 43 |
| C search wins confirmed deeper | 916 | 146 | 678 | threat>none 1 | 7 | 7 | 1 | 16 of 24 | 5 of 7 | 28 of 43 |
| both | 916 | 146 | 678 | threat>none 1 | 22 | 22 | 2 | 16 of 24 | 6 of 7 | 28 of 43 |

- T makes first sheet 27 (`seed-463`) right: Rxe7, the rook trade in front of Bxa2, leaves. The three
  trade-first moves the owner kept on the second sheet (R5.11 Bxc3+, R5.14 Bxc6+, R5.15 Nxe3) stay: each
  takes the defender. On the review's own position Bxg1 leaves and dxe4, Nxe4 stay.
- C takes Nxf6+ off the review's position (the verdict there becomes none) and leaves Nc7+ of example 8.
  It runs one material search per win it looks at: about 0.1 to 1 s each, inside `classify_threat`.
- `seed-997` is on both sheets (Rxc1+ leaves by either rule). `seed-1109` is on sheet C: Bxe4, the pawn
  win D-70's guard brought back next to Bxf4, leaves again.

## Spot-check T: every recorded key that "trade first is a delay" changes

16 of 1,740 questions. Label each: `ok` when the key after the change is right, otherwise `keep <move>`
for a move that leaves and is a threat of its own, `drop <move>` for a move that joins and is none, and a
comment after `#`.

### T1. `seed-113`

White to move, ES 0.75. [If White passes](https://lichess.org/analysis/standard/r4r1k/1bB1bnpp/p4n2/8/1p6/1BN2N2/PPPR1PPP/5RK1_b_-_-_1_18?color=white)

Verdict: threat -> threat. Key now: Bxf3, bxc3. Leaves: **Bxf3**. Joins: **-**. Key after: bxc3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| bxc3 | threat | threat | 0.436 | 2 | bxc3 bxc3 Bxf3 gxf3 Rac8 Bg3 Rxc3 |
| Bxf3 | threat | near (delay) | 0.399 | 2 | Bxf3 Na4 Bc6 Re1 Rae8 Rdd1 Ng5 |
| Rac8 | near (delay) | near (delay) | 0.399 | 2 | Rac8 Ba5 bxc3 Bxc3 Bxf3 gxf3 Ng5 |
| Rfc8 | near | near | 0.256 | - | Rfc8 Ne2 Bxf3 gxf3 Ng5 Kg2 Rxc7 |
| Bd8 | quiet (delay) | quiet (delay) | - | 2 | Bd8 Bxd8 bxc3 Bxf6 cxd2 |

Label: 

### T2. `seed-317`

White to move, ES 0.56. [If White passes](https://lichess.org/analysis/standard/1rb2rk1/p3b1pp/1p1Np3/2q1n3/4Q3/5N2/PP2BPPP/R4RK1_b_-_-_1_19?color=white)

Verdict: threat -> threat. Key now: Bxd6, Nxf3+, Qxd6. Leaves: **Nxf3+**. Joins: **-**. Key after: Bxd6, Qxd6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bxd6 | threat | threat | 0.375 | 3 | Bxd6 Ng5 Ng6 h4 Qe5 Qxe5 Bxe5 |
| Nxf3+ | threat | near (delay) | 0.372 | 3 | Nxf3+ Bxf3 Bxd6 Rad1 Bf4 Rd4 Bb7 |
| Qxd6 | threat | threat | 0.079 | - | Qxd6 Qxe5 Qxe5 Nxe5 Bf6 f4 g5 |
| Kh8 | quiet | quiet | 0.054 | - | Kh8 Nxc8 Nxf3+ Bxf3 Rbxc8 Rae1 Qc4 |

Label: 

### T3. `seed-828`

White to move, ES 0.34. [If White passes](https://lichess.org/analysis/standard/rnbq1rk1/pp3pp1/2p2n1p/2bBp3/4P3/P1N2Q1N/2PP1PPP/R1B2RK1_b_-_-_2_10?color=white)

Verdict: threat -> threat. Key now: Bxh3, cxd5. Leaves: **Bxh3**. Joins: **-**. Key after: cxd5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| cxd5 | threat | threat | 0.202 | 2 | cxd5 Nxd5 Nxd5 exd5 Nd7 d4 Bxd4 |
| Bg4 | near (delay) | near (delay) | 0.166 | 2 | Bg4 Qg3 cxd5 d3 Nbd7 Nxd5 Re8 |
| Bxh3 | threat | near (delay) | 0.161 | 2 | Bxh3 Qxh3 cxd5 d4 Bxd4 Bxh6 Qc8 |
| Bd4 | quiet | quiet | 0.054 | - | Bd4 Ba2 g5 Rb1 g4 Qd3 gxh3 |

Label: 

### T4. `seed-997`

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/r1r5/pp3k2/3qp2p/P3p3/3P1p2/4P3/Q5PP/R1R3K1_b_-_-_1_29?color=white)

Verdict: threat -> threat. Key now: Rxc1+, exd4, fxe3. Leaves: **Rxc1+**. Joins: **-**. Key after: exd4, fxe3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| exd4 | threat | threat | 0.108 | 1 | exd4 Rf1 dxe3 Rad1 Qe5 Qb1 Kf6 |
| fxe3 | threat | threat | 0.085 | 1 | fxe3 Rf1+ Kg8 dxe5 Qxe5 Rae1 Rc7 |
| Kg7 | quiet | quiet | 0.077 | - | Kg7 Qb3 Qd5 Qxd5 exd5 exf4 exd4 |
| Qd5 | quiet | quiet | 0.072 | - | Qd5 Qf2 Qe4 exf4 Qxd4 fxe5+ Qxf2+ |
| Rxc1+ | threat | quiet (delay) | - | 1 | Rxc1+ Rxc1 exd4 exf4 Qxf4 |

Label: 

### T5. `anchor-1905183-40`

White to move, ES 0.69. [If White passes](https://lichess.org/analysis/standard/r3r1k1/p4ppp/1p6/2BP4/2P5/2n5/P4PPP/R3R1K1_b_-_-_1_21?color=white)

Verdict: threat -> threat. Key now: Rxe1+, bxc5. Leaves: **Rxe1+**. Joins: **-**. Key after: bxc5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| bxc5 | threat | threat | 0.514 | 3 | bxc5 Rxe8+ Rxe8 f3 Kf8 a4 Ke7 |
| Rxe1+ | threat | near (delay) | 0.495 | 3 | Rxe1+ Rxe1 bxc5 Re7 Nxa2 Rc7 Kf8 |
| Nxd5 | near | near | 0.186 | 1 | Nxd5 cxd5 bxc5 d6 Rxe1+ Rxe1 Kf8 |
| f6 | quiet | quiet | 0.092 | - | f6 Bb4 Na4 Ba3 Rac8 Rxe8+ Rxe8 |
| Rec8 | quiet | quiet | - | 1 | Rec8 Be7 Rxc4 Re5 |

Label: 

### T6. `anchor-1596237-27`

Black to move, ES 0.45. [If Black passes](https://lichess.org/analysis/standard/r4rk1/1ppq1ppp/pbnp4/3NPb2/1PPP1Bn1/P4N2/4B1PP/R2Q1RK1_w_-_-_1_15?color=black)

Verdict: threat -> threat. Key now: Nxb6, exd6. Leaves: **Nxb6**. Joins: **-**. Key after: exd6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| exd6 | threat | threat | 0.265 | 1 | exd6 Be4 Nxb6 cxb6 d5 Na7 h3 |
| Nxb6 | threat | near (delay) | 0.257 | 1 | Nxb6 cxb6 h3 dxe5 hxg4 exf4 gxf5 |
| b5 | near | near | 0.174 | - | b5 Ne7 Nxb6 cxb6 h3 Ng6 hxg4 |
| c5 | near | near | 0.158 | - | c5 dxe5 dxe5 Ba7 Bc4 Be6 Qd3 |

Label: 

### T7. `anchor-2569396-29`

Black to move, ES 0.67. [If Black passes](https://lichess.org/analysis/standard/r3r1k1/pp3ppp/1qn1b3/2ppn3/1P6/P3P1P1/1BQP2BP/RN3RK1_w_-_-_1_16?color=black)

Verdict: threat -> threat. Key now: Bxe5, Qxc5, bxc5. Leaves: **Bxe5**. Joins: **-**. Key after: Qxc5, bxc5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| bxc5 | threat | threat | 0.177 | 1 | bxc5 Qa5 Nc3 Rad8 d4 Nc4 Rae1 |
| Nc3 | near | near | 0.154 | - | Nc3 cxb4 Nxd5 Bxd5 Bxd5 Rad8 Bb3 |
| Bxe5 | threat | quiet (delay) | 0.140 | 1 | Bxe5 Nxe5 bxc5 Qd8 Nc3 Rc8 Rf4 |
| Qxc5 | threat | threat | 0.129 | 1 | Qxc5 Nd3 Qxb6 axb6 Bc3 b5 a4 |

Label: 

### T8. `anchor-1242943-62`

White to move, ES 0.51. [If White passes](https://lichess.org/analysis/standard/8/pp2pk2/3p2p1/6P1/2bPP3/1N3P2/PP2q3/1K1R3R_b_-_-_4_32?color=white)

Verdict: threat -> threat. Key now: Bxb3, Qxf3. Leaves: **Bxb3**. Joins: **-**. Key after: Qxf3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxf3 | threat | threat | 0.029 | 2 | Qxf3 Ka1 Qe3 e5 dxe5 Rde1 Qxg5 |
| Kg8 | quiet (delay) | quiet (delay) | 0.023 | 1 | Kg8 Na5 Ba6 Ka1 Qxf3 e5 dxe5 |
| Qe3 | quiet (delay) | quiet (delay) | 0.012 | 1 | Qe3 Rhe1 Qxf3 Nd2 Bd3+ Ka1 Qg4 |
| Bxb3 | threat | quiet (delay) | - | 1 | Bxb3 axb3 Qxf3 Rh7+ Kg8 |
| Kf8 | quiet (delay) | quiet (delay) | - | 1 | Kf8 Na5 Bd3+ Ka1 Qxf3 |
| Ke8 | quiet (delay) | quiet (delay) | - | 1 | Ke8 Na5 Bd3+ Ka1 Qxf3 |
| Kg7 | quiet (delay) | quiet (delay) | - | 1 | Kg7 Na5 Bd3+ Ka1 Qxf3 |
| Ba6 | quiet (delay) | quiet (delay) | - | 1 | Ba6 Na5 Qxf3 Rh7+ Kg8 |
| Bb5 | quiet (delay) | quiet (delay) | - | 1 | Bb5 Na5 Qxf3 Rh7+ Kg8 |
| Bd3+ | quiet (delay) | quiet (delay) | - | 1 | Bd3+ Ka1 Qxf3 Nd2 Qg4 |
| Qg2 | quiet (delay) | quiet (delay) | - | 1 | Qg2 Na5 Bd3+ Ka1 Qxf3 |
| b6 | quiet (delay) | quiet (delay) | - | 1 | b6 Nd2 Qd3+ Kc1 Bxa2 |
| a6 | quiet (delay) | quiet (delay) | - | 1 | a6 Na5 Bd3+ Ka1 Qxf3 |
| b5 | quiet (delay) | quiet (delay) | - | 1 | b5 Na5 Qxf3 Rh7+ Kg8 |

Label: 

### T9. `anchor-2544665-42-lead3`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r3qrk1/1b3p2/4pbpp/1pQ1N3/8/4P3/PP3PPP/1BR1K2R_b_K_-_2_19?color=white)

Verdict: threat -> threat. Key now: Bxe5, Bxg2, Rc8. Leaves: **Bxe5**. Joins: **-**. Key after: Bxg2, Rc8.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rc8 | threat | threat | 0.327 | 2 | Rc8 Qxc8 Bxc8 f4 Bxe5 fxe5 Qd8 |
| Bd5 | quiet | quiet | 0.092 | - | Bd5 e4 Bxe5 exd5 Bxb2 Rd1 exd5+ |
| Be7 | quiet (delay) | quiet (delay) | 0.090 | 1 | Be7 Qb6 Bxg2 Rg1 Rc8 Rd1 Bc5 |
| Bxg2 | threat | threat | 0.054 | 1 | Bxg2 Rg1 Rc8 Qxc8 Qxc8 Rxc8 Rxc8 |
| Bxe5 | threat | quiet (delay) | - | 1 | Bxe5 Qxe5 Bxg2 Rg1 |
| Kh7 | quiet (delay) | quiet (delay) | - | 1 | Kh7 Nc6 Bxc6 Qxc6 Qxc6 Rxc6 Bxb2 |
| Bg7 | quiet (delay) | quiet (delay) | - | 1 | Bg7 Nc6 Bxc6 Qxc6 Qxc6 Rxc6 Bxb2 |
| h5 | quiet (delay) | quiet (delay) | - | 1 | h5 Nc6 Bxc6 Qxc6 Qxc6 Rxc6 Bxb2 |

Label: 

### T10. `anchor-1876170-35-lead3`

Black to move, ES 0.40. [If Black passes](https://lichess.org/analysis/standard/3rk2r/ppp1q1pp/5b2/4p3/2P1P3/1P3Q2/1P3PPP/RN1R2K1_w_k_-_1_16?color=black)

Verdict: threat -> threat. Key now: Rxa7, Rxd8+. Leaves: **Rxd8+**. Joins: **-**. Key after: Rxa7.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nc3 | quiet | quiet | 0.043 | - | Nc3 c6 Rxd8+ Qxd8 Rd1 Qb6 Qh5+ |
| Qh5+ | quiet | quiet | 0.040 | - | Qh5+ g6 Rxd8+ Qxd8 Qe2 O-O Nd2 |
| Rxd8+ | threat | quiet (delay) | 0.040 | 1 | Rxd8+ Qxd8 Nc3 O-O Rd1 Qe8 Qe3 |
| Nd2 | quiet | quiet | 0.035 | - | Nd2 O-O Qe2 Rd6 Nf1 Rxd1 Rxd1 |
| Rxa7 | threat | threat | - | 1 | Rxa7 Rb8 Ra5 Rg8 |

Label: 

### T11. `anchor-1583885-62-lead1`

White to move, ES 0.68. [If White passes](https://lichess.org/analysis/standard/8/8/Bp1k1n2/2pb4/6r1/P1NP4/3b1PP1/2R1R1K1_b_-_-_2_31?color=white)

Verdict: threat -> threat. Key now: Bxc1, Bxe1, Rxg2+. Leaves: **Rxg2+**. Joins: **-**. Key after: Bxc1, Bxe1.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rxg2+ | threat | near (delay, smaller) | 0.232 | 3 | Rxg2+ Kf1 Bf3 Nb5+ Kd7 Nd4 cxd4 |
| Bf3 | near (delay) | near (delay) | 0.228 | 2 | Bf3 Kf1 Rxg2 Nb5+ Kd7 Nd4 cxd4 |
| Bxg2 | near (smaller) | near (smaller) | 0.176 | 1 | Bxg2 Bc8 Rg7 Nb5+ Kd5 Be6+ Kc6 |
| Bxc1 | threat | threat | 0.165 | 2 | Bxc1 Nxd5 Nxd5 Rxc1 Nf4 Rc4 Rxg2+ |
| Bxe1 | threat | threat | - | 3 | Bxe1 Nxd5 Bxf2+ Kxf2 Kxd5 |
| Bxc3 | quiet | quiet | - | 1 | Bxc3 Rxc3 Bxg2 Bc8 |
| Ng8 | quiet | quiet | - | 1 | Ng8 Nb5+ Kd7 f3 Bxf3 |
| Nh7 | quiet | quiet | - | 1 | Nh7 Nb5+ Kd7 f3 Bxf3 |
| Nh5 | quiet | quiet | - | 1 | Nh5 Nb5+ Kd7 Re5 Bxg2 |
| Ba8 | quiet | quiet | - | 1 | Ba8 Nb5+ Kd7 f3 Bxf3 |
| Bc6 | quiet (delay) | quiet (delay) | - | 2 | Bc6 Nb5+ Bxb5 Bxb5 Bxe1 Rxe1 |
| Rg8 | quiet (delay) | quiet (delay) | - | 2 | Rg8 Nxd5 Nxd5 Bb7 Bxe1 Rxe1 |
| Rg7 | quiet (delay) | quiet (delay) | - | 2 | Rg7 Nxd5 Nxd5 Bc8 Bxe1 Rxe1 |
| Rg6 | quiet (delay) | quiet (delay) | - | 2 | Rg6 Nxd5 Nxd5 Bc8 Bxe1 Rxe1 |
| Rg5 | quiet | quiet | - | 1 | Rg5 Nxd5 Nxd5 f4 Bxc1 fxg5 Bxg5 |
| Rh4 | quiet | quiet | - | 1 | Rh4 Nxd5 Nxd5 g3 Bxc1 gxh4 Bxa3 |
| Rf4 | quiet | quiet | - | 1 | Rf4 Nxd5 Nxd5 g3 Bxc1 gxf4 Bxf4 |

Label: 

### T12. `anchor-1578402-26-lead5`

White to move, ES 0.63. [If White passes](https://lichess.org/analysis/standard/rn1q1rk1/ppp3bp/5ppn/3pp3/3P1Bb1/2NBPN2/PPPQ1PPP/2KR3R_b_-_-_1_9?color=white)

Verdict: threat -> threat. Key now: Bxf3, exf4. Leaves: **Bxf3**. Joins: **-**. Key after: exf4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| exf4 | threat | threat | 0.410 | 2 | exf4 e4 dxe4 Bxe4 Nc6 h3 Bc8 |
| Bxf3 | threat | near (delay) | 0.318 | 2 | Bxf3 Bxh6 Bxd1 Bxg7 Kxg7 Qxd1 exd4 |
| Nf7 | quiet | quiet | 0.316 | - | Nf7 dxe5 fxe5 Bg3 e4 Be2 exf3 |
| e4 | quiet | quiet | 0.264 | 1 | e4 Nxe4 dxe4 Bxe4 c6 h3 Be6 |
| g5 | quiet (delay) | quiet (delay) | - | 1 | g5 dxe5 gxf4 exf4 |

Label: 

### T13. `anchor-553072-65-lead5`

Black to move, ES 0.59. [If Black passes](https://lichess.org/analysis/standard/1r1r2k1/2p4p/b2p4/2pPbN2/p3BP2/P5PP/6K1/1RR5_w_-_-_1_29?color=black)

Verdict: threat -> threat. Key now: Rxb8, fxe5. Leaves: **Rxb8**. Joins: **-**. Key after: fxe5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| fxe5 | threat | threat | 0.423 | 3 | fxe5 Rb3 Ra1 Rb2+ Rc2 Rxc2+ Bxc2 |
| Rxb8 | threat | near (delay) | 0.392 | 3 | Rxb8 Rxb8 fxe5 Rb3 e6 Rxa3 g4 |
| Ne7+ | near | near | 0.363 | 1 | Ne7+ Kf8 Nc6 Rb2+ Kh1 Bxf4 gxf4 |
| Nh6+ | near (delay) | near (delay) | 0.334 | 2 | Nh6+ Kg7 Nf5+ Kf6 fxe5+ Kxe5 Bc2 |

Label: 

### T14. `anchor-1103264-52-lead3`

White to move, ES 0.44. [If White passes](https://lichess.org/analysis/standard/r3r1k1/p1q2pbp/2p3p1/1pN2b2/8/1P3B1P/P1Q2PP1/3RR1K1_b_-_-_4_24?color=white)

Verdict: threat -> threat. Key now: Bxc2, Rxe1+. Leaves: **Rxe1+**. Joins: **-**. Key after: Bxc2.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bxc2 | threat | threat | 0.366 | 9 | Bxc2 Rc1 Rxe1+ Rxe1 Rd8 Bg4 Bd4 |
| Rxe1+ | threat | near (delay) | 0.363 | 9 | Rxe1+ Rxe1 Bxc2 Ne6 fxe6 Rxe6 Kh8 |
| Qf4 | quiet | quiet | 0.060 | - | Qf4 Qc1 Qxc1 Rxc1 Bb2 Rcd1 Ba3 |
| Bd4 | quiet | quiet | 0.054 | - | Bd4 Ne4 Be5 Qc5 Rad8 Rxd8 Rxd8 |

Label: 

### T15. `anchor-2526702-52-lead3`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r6k/pp3r2/7p/2pp4/3Pn1Q1/2q4P/P5P1/R4RK1_b_-_-_1_24?color=white)

Verdict: threat -> threat. Key now: Qxd4+, Rxf1+, cxd4. Leaves: **Rxf1+**. Joins: **Qe3+**. Key after: Qe3+, Qxd4+, cxd4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rg8 | near (delay) | near (delay) | 0.392 | 1 | Rg8 Qe2 Qxd4+ Kh2 Rxf1 Qxf1 Qg7 |
| Qxd4+ | threat | threat | 0.385 | 1 | Qxd4+ Kh2 Qe5+ Kg1 Rg8 Qh4 Rxf1+ |
| Rg7 | quiet | quiet | 0.381 | 1 | Rg7 Qf3 Qxd4+ Kh2 Qe5+ Qf4 Qxf4+ |
| Rxf1+ | threat | near (delay) | 0.368 | 1 | Rxf1+ Rxf1 Qxd4+ Kh2 Qe5+ Kg1 Rg8 |
| cxd4 | threat | threat | - | 1 | cxd4 Rxf7 Qxa1+ Kh2 Qxa2 Rxb7 |
| Raf8 | quiet (delay) | quiet (delay) | - | 1 | Raf8 Qe2 Rxf1+ Rxf1 Rxf1+ Kxf1 cxd4 |
| Qe3+ | quiet (delay) | threat | - | 1 | Qe3+ Kh2 Rxf1 Rxf1 cxd4 |
| c4 | quiet (delay) | quiet (delay) | - | 1 | c4 Rxf7 Qxd4+ Kh2 Qxa1 |

Label: 

### T16. `anchor-1617661-23-lead1`

Black to move, ES 0.44. [If Black passes](https://lichess.org/analysis/standard/r2qk2r/pppb2pp/2nbpp2/1N1p4/3P4/3QPNP1/PPP2PP1/2KR1B1R_w_kq_-_7_12?color=black)

Verdict: threat -> threat. Key now: Nxd6+, Rxh7. Leaves: **Nxd6+**. Joins: **-**. Key after: Rxh7.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxd6+ | threat | quiet (delay) | 0.084 | 1 | Nxd6+ cxd6 Rxh7 Rxh7 Qxh7 Qe7 Qh5+ |
| Rxh7 | threat | threat | 0.082 | 1 | Rxh7 Rxh7 Qxh7 Qe7 Nxd6+ cxd6 Qh5+ |
| e4 | quiet | quiet | 0.065 | - | e4 dxe4 Qxe4 Qe7 Nxd6+ cxd6 d5 |
| a3 | quiet | quiet | 0.036 | - | a3 f5 g4 fxg4 Rxh7 Kf7 Rxh8 |

Label: 

## Spot-check C: every recorded key that "search wins confirmed deeper" changes

7 of 1,740 questions. Same labels. A move the defender wins back is no forced win any more, so under
"after" it shows its engine reading, or `-` when the engine does not list it.

### C1. `seed-378`

Black to move, ES 0.35. [If Black passes](https://lichess.org/analysis/standard/2rr3k/8/pq2p1p1/1p6/3n1Q2/P2B1P1P/1P3RP1/R5K1_w_-_-_1_31?color=black)

Verdict: threat -> threat. Key now: Bxg6, Qf6+, Qh6+. Leaves: **Qh6+**. Joins: **-**. Key after: Bxg6, Qf6+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qh6+ | threat | near | 0.165 | 1 | Qh6+ Kg8 Qxg6+ Kf8 Qf6+ Kg8 Qg5+ |
| Qf6+ | threat | threat | 0.162 | 1 | Qf6+ Kg8 Qxg6+ Kf8 Re1 Rd7 Qh6+ |
| Qe5+ | quiet (delay) | quiet (delay) | 0.117 | 1 | Qe5+ Kg8 Qg5 Rd7 Re1 Rg7 Qe3 |
| Qf7 | quiet | quiet | 0.055 | - | Qf7 Nf5 Qf6+ Kh7 Bxf5 gxf5 Re1 |
| Bxg6 | threat | threat | - | - | Bxg6 |

Label: 

### C2. `seed-773`

White to move, ES 0.61. [If White passes](https://lichess.org/analysis/standard/rn2k2r/3bnppp/2p3q1/4p1B1/Bbp1P3/2N2N2/PP3PPP/R2Q1RK1_b_kq_-_8_14?color=white)

Verdict: threat -> threat. Key now: Bxc3. Leaves: **Bxc3**. Joins: **f6**. Key after: f6.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg4 | quiet | quiet | 0.085 | - | Bg4 Nxe5 Bxd1 Nxg6 Bxa4 Nxh8 Bc2 |
| Bxc3 | threat | quiet | 0.077 | 1 | Bxc3 bxc3 Bg4 Bxe7 Kxe7 Nxe5 Bxd1 |
| f6 | quiet (delay) | threat | 0.074 | 1 | f6 Be3 Bh3 Ne1 Nd7 a3 Ba5 |
| Bh3 | quiet | quiet | 0.044 | - | Bh3 Rc1 h6 Nd5 Bd6 Ne3 hxg5 |

Label: 

### C3. `seed-997`

White to move, ES 0.57. [If White passes](https://lichess.org/analysis/standard/r1r5/pp3k2/3qp2p/P3p3/3P1p2/4P3/Q5PP/R1R3K1_b_-_-_1_29?color=white)

Verdict: threat -> threat. Key now: Rxc1+, exd4, fxe3. Leaves: **Rxc1+**. Joins: **-**. Key after: exd4, fxe3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| exd4 | threat | threat | 0.108 | 1 | exd4 Rf1 dxe3 Rad1 Qe5 Qb1 Kf6 |
| fxe3 | threat | threat | 0.085 | 1 | fxe3 Rf1+ Kg8 dxe5 Qxe5 Rae1 Rc7 |
| Kg7 | quiet | quiet | 0.077 | - | Kg7 Qb3 Qd5 Qxd5 exd5 exf4 exd4 |
| Qd5 | quiet | quiet | 0.072 | - | Qd5 Qf2 Qe4 exf4 Qxd4 fxe5+ Qxf2+ |
| Rxc1+ | threat | - | - | 1 | Rxc1+ Rxc1 exd4 exf4 Qxf4 |

Label: 

### C4. `seed-1109`

White to move, ES 0.48. [If White passes](https://lichess.org/analysis/standard/r3qrk1/p1p2ppp/5n2/3Pbb2/1p1nNB2/1B1P4/PPP2PPP/R2QR1K1_b_-_-_1_13?color=white)

Verdict: threat -> threat. Key now: Bxe4, Bxf4. Leaves: **Bxe4**. Joins: **-**. Key after: Bxf4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bxe4 | threat | near | 0.228 | 1 | Bxe4 Bxe5 Qxe5 dxe4 Nxb3 cxb3 Rfe8 |
| Bxf4 | threat | threat | 0.174 | - | Bxf4 Nxf6+ gxf6 Rxe8 Raxe8 c3 Ne2+ |
| Nxe4 | near | near | 0.150 | - | Nxe4 dxe4 Bd7 Bxe5 Qxe5 f4 Qf6 |
| Bg6 | quiet | quiet | 0.143 | - | Bg6 Nxf6+ gxf6 h4 Bxf4 Rxe8 Rfxe8 |

Label: 

### C5. `anchor-2206152-40`

White to move, ES 0.50. [If White passes](https://lichess.org/analysis/standard/3q1rk1/1p2bppp/p2p1n2/P2Pp3/Nr2P3/5Q1P/1B3PP1/R3R1K1_b_-_-_1_21?color=white)

Verdict: threat -> threat. Key now: Qe8, Qxa5. Leaves: **Qe8**. Joins: **-**. Key after: Qxa5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qe8 | threat | quiet | 0.135 | 1 | Qe8 Qa3 Rxe4 Rxe4 Nxe4 Qb4 f5 |
| Qxa5 | threat | threat | 0.068 | - | Qxa5 Bc3 Qxa4 Rxa4 Rxa4 Bd2 b5 |
| Qb8 | quiet | quiet | 0.035 | - | Qb8 Bc3 Rb5 Reb1 Bd8 Rxb5 axb5 |
| Rb5 | quiet | quiet | 0.029 | - | Rb5 Bc3 Qb8 Rec1 Bd8 Nb2 Nd7 |

Label: 

### C6. `anchor-807474-26`

White to move, ES 0.58. [If White passes](https://lichess.org/analysis/standard/rn2k1nr/pb1q4/1p5p/2p1b3/2B1P1p1/P1N5/1PP2PPP/R1BQ1RK1_b_-_-_1_14?color=white)

Verdict: threat -> threat. Key now: Bxc3, Qxd1. Leaves: **Qxd1**. Joins: **-**. Key after: Bxc3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxd1 | threat | near | 0.262 | 1 | Qxd1 Rxd1 Nf6 Nd5 Nbd7 a4 Nxd5 |
| Bxc3 | threat | threat | 0.198 | 1 | Bxc3 bxc3 Qxd1 Rxd1 Nc6 Bf4 Na5 |
| Ne7 | near | near | 0.192 | - | Ne7 Nd5 Nxd5 Bxd5 Bxd5 exd5 Kd8 |
| Nf6 | near | near | 0.170 | - | Nf6 Nd5 Bxd5 exd5 Qd6 g3 Nbd7 |

Label: 

### C7. `anchor-1103236-24-lead1`

White to move, ES 0.32. [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/ppn2ppp/4p3/2pP4/2P1pN2/2P5/P4PPP/R2QKB1R_b_KQ_-_2_12?color=white)

Verdict: threat -> none. Key now: g5. Leaves: **g5**. Joins: **-**. Key after: -.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| e5 | quiet | quiet | 0.083 | - | e5 Ne2 Ne8 Nc1 e3 Qe2 exf2+ |
| Qd6 | quiet | quiet | 0.043 | - | Qd6 Qd2 e5 Ne2 f5 f3 exf3 |
| b6 | quiet | quiet | 0.033 | - | b6 dxe6 Qf6 Qd2 Bxe6 Be2 Rad8 |
| Qf6 | quiet | quiet | 0.027 | - | Qf6 Qd2 Rd8 Rd1 Ne8 Be2 e5 |
| g5 | threat | - | - | 1 | g5 Nh5 exd5 cxd5 Nxd5 |

Label: 
