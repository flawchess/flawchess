# Threat Check rule candidates, round 5 (2026-12-11)

The three grader findings of the Phase 273 close review (G1 to G3), settled in Phase 282 (D-10). All
three are switches on `GraderRules` and are **on in the registry** (rules version 2), switched on by
Claude on the proposal below (Phase 282 working mode). The owner's label decides: a `Label:` line that
disagrees with the proposal turns the rule or the entry back.

- **G1 `symmetric_order`.** The material search tries moves in a fixed order that is the same with
  colours swapped (`threat_material._Search._order_key`: captures by victim and capturer, promotions,
  then the highest to-square and from-square counted from the back rank of the side that moves first).
  Before, equal moves came in the move generator's order, and the line the delay, trade and parry tests
  read could differ between a position and its mirror image.
- **G2 `confirm_cap_incomplete`.** When the deeper confirmation of a search-only win (D-72) hits the
  node cap, the win stays in the key and the verdict is marked incomplete (`unconfirmed`), so the drill
  asks no question there. The analysis board still draws the arrows (it draws a capped search too).
- **G3 `mate_sets_tier`.** Next to a forced mate only the fastest mate (or mates) is the key. A slower
  mate is a delay, a move that forces material rides on the mate, a capture that pays on its own square
  is a smaller threat (one point, the window goes on), and no engine line is a threat.

## Measurement

Graded from the committed recordings by `scripts/threat_check/measure_rules.py` (1,742 recorded
questions; the rules before round 5 on a recording of the old move order).

| | before round 5 | round 5 |
|---|---|---|
| Second sheet R5, keys equal to the owner's (24) | 16 | 16 |
| First sheet, named keys equal to the owner's (7) | 6 | 6 |
| First sheet, verdicts equal to the label (43) | 28 | 28 |
| threat / unclear / none | 915 / 139 / 688 | 916 / 139 / 687 |
| questions not asked (node cap, main search or confirmation) | 2 | 0 |
| anchors with the game reply in the key (363) | 85 | 82 |
| questions with a smaller threat | 121 | 129 |

No owner label changes. The three anchors that lose the game reply are G3 cases (the reply was a
capture next to a mate; it is a smaller threat now).

Per rule, against the registry: G1 changes 10 keys (26 moves leave, 4 join, one verdict from none to
threat) and asks 3 questions the old order lost to the node cap; G3 changes 22 keys (39 moves leave,
none joins); G2 changes nothing, because under the new order no confirmation hits the cap (the review's
case, `seed-88`, finishes now). The exchange count's tie-break between two attackers of the same value
(`capture_gain`, changed with G1 and not behind a switch) changes none of the 1,742 keys.

Colour symmetry (`measure_rules.py --mirror`, every question graded again with colours swapped under a
fresh material search): **0 of 1,742 recorded questions and 0 of 74 fixture entries differ** (verdict,
key, smaller threats, the reading of every line, completeness). Under the old order 115 questions and 6
fixture entries differed, 14 questions and one fixture entry (`overlay-18`) in the key or the verdict.

G1 was decided as a fixed order, not as "test every equal-valued line" (CONTEXT.md left it to this
measurement): the labels do not tell the two apart, the fixed order is free (it searches 6% fewer nodes
than the old one), and a port gets the same lines. What it does not solve is entry 10 of the first
sheet: the deeper confirmation still hangs on which equal defence the search returns.

## G1: every recorded key the fixed move order changes

11 of 1,742 questions. Each entry reads from the rules before round 5 ("now") to the registry ("after"). Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `seed-88`

White to move, ES 0.53. [If White passes](https://lichess.org/analysis/standard/r2q1rk1/1bp1bppp/1p2p3/p1np2P1/2P1n3/1PN1PN2/PBQPBP1P/R3K1R1_b_Q_-_2_12?color=white)

Verdict: threat -> threat. Key now: Bxg5, Nxg5, dxc4. Leaves: **-**. Joins: **-**. Key after: Bxg5, Nxg5, dxc4. Asked now, not before (node cap).

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxg5 | threat | threat | 0.128 | 1 | Nxg5 Nxg5 Bxg5 cxd5 exd5 d4 Ne6 |
| Nxc3 | quiet | quiet | 0.118 | - | Nxc3 Qxc3 f6 cxd5 Bxd5 Rc1 Bxf3 |
| f6 | quiet | quiet | 0.114 | - | f6 cxd5 Nxc3 Bxc3 Bxd5 d3 fxg5 |
| a4 | quiet | quiet | 0.094 | - | a4 Nxa4 Nxa4 bxa4 Nc5 cxd5 Bxd5 |
| dxc4 | threat | threat | - | 1 | dxc4 Nxe4 Nxe4 bxc4 Bxg5 |
| Bxg5 | threat | threat | - | 1 | Bxg5 Nxg5 Nxg5 cxd5 exd5 |

Proposed (Claude): ok  # same key. It is asked again: the deeper confirmation of dxc4 finishes under the new order (the review's G2 case, where it hit the node cap).

Label: ok # although I believe dxc4 is just a trade, delaying the capture of the pawn on g5. Alos Bxg5 is a big blunder, because Nxg5 is actually not the correct response, but Nxe4 is. Not sure why the engine didn't see that.

### 2. `seed-505`

White to move, ES 0.42. [If White passes](https://lichess.org/analysis/standard/4kb1r/p4ppp/1qp1pn2/3p4/3P1B2/1P5P/P2NQPP1/2R3K1_b_k_-_1_17?color=white)

Verdict: threat -> threat. Key now: Qxd4. Leaves: **Qxd4**. Joins: **Ba3**. Key after: Ba3.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Ba3 | quiet (delay) | threat | 0.014 | 1 | Ba3 Rc2 O-O Nf3 Rc8 Be3 Ne4 |
| h6 | quiet | quiet | 0.013 | - | h6 b4 Bxb4 Rb1 Qa5 Nb3 Qb5 |
| Bb4 | quiet | quiet | 0.010 | - | Bb4 Nf3 O-O Rc2 Rc8 g3 Be7 |
| Qxd4 | threat | - | - | 1 | Qxd4 Bb8 Bc5 Bc7 |

Proposed (Claude): ok  # neutral, a weak key before and after. The engine rates neither move (every line costs under 0.02). The new line for Qxd4 lets White win the pawn back (Rxc6), so the confirmation takes it out, and Ba3, its delay before, moves up.

Label: ok # Qxd4 is not a threat, it's a huge blunder, countered by Be3. Again, the lichess engine shows it, but our best line give Bb8 as the best response, blundering right back. 

### 3. `seed-1416`

White to move, ES 0.73. [If White passes](https://lichess.org/analysis/standard/2kr4/ppp2bpp/8/8/1b1n4/2N5/PPPP1PPP/1RB2RK1_b_-_-_5_15?color=white)

Verdict: threat -> threat. Key now: Bxc3, Nxc2. Leaves: **Bxc3**. Joins: **-**. Key after: Nxc2.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxc2 | threat | threat | 0.084 | 1 | Nxc2 d4 Rxd4 Be3 Rd7 Rbd1 Bxc3 |
| Bg6 | quiet (delay) | quiet (delay) | 0.039 | 1 | Bg6 d3 Nxc2 Bg5 Rd7 Ne4 Rxd3 |
| Rd7 | quiet (delay) | quiet (delay) | 0.028 | 1 | Rd7 d3 Nxc2 Bg5 Bc5 Rbc1 Nb4 |
| Bxc3 | threat | quiet (delay) | - | 1 | Bxc3 dxc3 Bxa2 Ra1 |
| Rh8 | quiet (delay) | quiet (delay) | - | 1 | Rh8 Ne4 Bxa2 Ra1 |
| Rg8 | quiet (delay) | quiet (delay) | - | 1 | Rg8 Ne4 Bxa2 Ra1 |
| Rf8 | quiet (delay) | quiet (delay) | - | 1 | Rf8 Ne4 Bxa2 Ra1 |
| Re8 | quiet (delay) | quiet (delay) | - | 1 | Re8 Na4 Bxa2 Ra1 |
| Rd6 | quiet (delay) | quiet (delay) | - | 1 | Rd6 Ne4 Rb6 Ng5 Bxa2 |
| Kb8 | quiet (delay) | quiet (delay) | - | 1 | Kb8 Ne4 Bxa2 Ra1 |
| Kd7 | quiet (delay) | quiet (delay) | - | 1 | Kd7 Ne4 Bxa2 Ra1 |
| Bg8 | quiet (delay) | quiet (delay) | - | 1 | Bg8 Ne4 Bxa2 Ra1 |
| Be8 | quiet (delay) | quiet (delay) | - | 1 | Be8 Ne4 Nxc2 Ng5 |
| Be6 | quiet (delay) | quiet (delay) | - | 1 | Be6 Ne4 Bxa2 Ra1 |
| Bh5 | quiet (delay) | quiet (delay) | - | 1 | Bh5 Ne4 Nxc2 Ng5 |
| Bf8 | quiet (delay) | quiet (delay) | - | 1 | Bf8 Ne4 Bxa2 Ra1 |
| Be7 | quiet (delay) | quiet (delay) | - | 1 | Be7 Ne4 Bxa2 Ra1 |
| Bd6 | quiet (delay) | quiet (delay) | - | 1 | Bd6 Ne4 Bxa2 Nxd6+ cxd6 |
| h6 | quiet (delay) | quiet (delay) | - | 1 | h6 Ne4 Bxa2 Ra1 |
| g6 | quiet (delay) | quiet (delay) | - | 1 | g6 Ne4 Bxa2 Ra1 |
| c6 | quiet (delay) | quiet (delay) | - | 1 | c6 Ne4 Bxa2 Ra1 |
| b6 | quiet (delay) | quiet (delay) | - | 1 | b6 Ne4 Bxa2 Ra1 |
| a6 | quiet (delay) | quiet (delay) | - | 1 | a6 Ne4 Bxa2 Ra1 |
| h5 | quiet (delay) | quiet (delay) | - | 1 | h5 Ne4 Bxa2 Ra1 |
| c5 | quiet (delay) | quiet (delay) | - | 1 | c5 Ne4 Bxa2 Ra1 |
| a5 | quiet (delay) | quiet (delay) | - | 1 | a5 Ne4 Bxa2 Ra1 |

Proposed (Claude): ok  # arguable. Bxc3 dxc3 wins one pawn a move later than Nxc2 does. The old line took a2 (which Bxc3 unguards), the new one takes c2, the pawn Nxc2 takes at once, so it reads as a trade in front of the same capture. `keep Bxc3` if taking the guard of a2 should count here as in R5.11.

Label: ok

### 4. `anchor-2206152-40`

White to move, ES 0.50. [If White passes](https://lichess.org/analysis/standard/3q1rk1/1p2bppp/p2p1n2/P2Pp3/Nr2P3/5Q1P/1B3PP1/R3R1K1_b_-_-_1_21?color=white)

Verdict: threat -> threat. Key now: Qxa5. Leaves: **-**. Joins: **Qe8**. Key after: Qe8, Qxa5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qe8 | quiet | threat | 0.135 | - | Qe8 Qa3 Rxe4 Rxe4 Nxe4 Qb4 f5 |
| Qxa5 | threat | threat | 0.068 | - | Qxa5 Bc3 Qxa4 Rxa4 Rxa4 Bd2 b5 |
| Qb8 | quiet | quiet | 0.035 | - | Qb8 Bc3 Rb5 Reb1 Bd8 Rxb5 axb5 |
| Rb5 | quiet | quiet | 0.029 | - | Rb5 Bc3 Qb8 Rec1 Bd8 Nb2 Nd7 |

Proposed (Claude): ok  # Qe8 is the engine's first line (0.135) and forces a pawn. The old line ended where White wins it back, the new one holds.

Label: ok # lichess show Qe8 at -2.0 vs. the second best move Qxa5 at -1.2

### 5. `anchor-246976-43-lead1`

Black to move, ES 0.68. [If Black passes](https://lichess.org/analysis/standard/2b2r2/1pqn1pkp/3p1np1/1Pp5/6P1/r1B5/P1R1PPBP/Q4RK1_w_-_-_1_22?color=black)

Verdict: threat -> threat. Key now: Bb2, Bxf6+, Qb2, g5. Leaves: **Bb2, Qb2, g5**. Joins: **-**. Key after: Bxf6+. Asked now, not before (node cap).

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| g5 | threat | near (delay) | 0.302 | 3 | g5 h6 Bxf6+ Kh7 Bg7 Rg8 Rc3 |
| b6 | near | near | 0.218 | 1 | b6 Qxb6 g5 Kg8 gxf6 Ra6 Qc1 |
| Bb2 | threat | near (delay) | 0.205 | 2 | Bb2 Ra4 g5 h6 Bxf6+ Nxf6 Qxf6+ |
| Bxf6+ | threat | threat | 0.160 | 2 | Bxf6+ Nxf6 g5 Qe7 Rd1 Ra4 h3 |
| Rd1 | quiet | quiet | - | 1 | Rd1 Ne5 Qc1 Rxc3 Rxc3 Bxg4 |
| Qb2 | threat | quiet (delay) | - | 2 | Qb2 Rxc3 Rxc3 Rh8 |
| Qc1 | quiet | quiet | - | 1 | Qc1 Rxc3 Rxc3 Nxg4 |

Proposed (Claude): ok  # a new question: the old order hit the node cap here. Not a round 5 matter, but visible now: g5 wins the pinned knight outright (3, the engine's first line at 0.30) and reads as a delay of Bxf6+ (2), which takes on f6 sooner (D-67), missing the stand-out exemption by 0.008. A trainer who draws g5 gets a wrong arrow. A candidate for the next round.

Label: threat g5 #  lichess shows g5 at +1.5 vs the second best move b6 at +0.4. White wins the pinned knight the next move. 

### 6. `anchor-1611917-35-lead1`

Black to move, ES 0.56. [If Black passes](https://lichess.org/analysis/standard/2b1r1k1/pr1nqppp/2p5/1p1p4/3PnQ1P/PBN2N2/1PP3P1/4RRK1_w_-_-_1_18?color=black)

Verdict: threat -> threat. Key now: Ng5. Leaves: **Ng5**. Joins: **Nxe4**. Key after: Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Ng5 | threat | near (delay) | 0.309 | 1 | Ng5 Ndf6 Ncxe4 dxe4 Bxf7+ Qxf7 Nxf7 |
| Nxe4 | near (delay) | threat | 0.307 | 1 | Nxe4 dxe4 Ng5 Nf6 Bxf7+ Qxf7 Nxf7 |
| Rxe4 | near | near | 0.197 | - | Rxe4 dxe4 Ng5 Rf8 Nxf7 b4 Qd6 |
| Nd2 | near | near | 0.193 | - | Nd2 Ndf6 Ndxe4 dxe4 Nxe4 Nxe4 Rxe4 |
| Nxd5 | quiet (delay) | quiet (delay) | - | 1 | Nxd5 cxd5 Bxd5 Ndf6 Bxb7 Bxb7 |

Proposed (Claude): ok  # neutral: Ng5 and Nxe4 are one threat in two move orders (0.309 and 0.307). The capture is now the key and the knight move its delay; before it was the other way round.

Label: 

### 7. `anchor-1611917-35-lead2`

Black to move, ES 0.44. [If Black passes](https://lichess.org/analysis/standard/1rb1r1k1/p2nqppp/2p5/1p1p4/3PnQ2/PBN2N2/1PP3PP/4RRK1_w_-_-_3_17?color=black)

Verdict: threat -> threat. Key now: Ng5, Nxd5, Nxe4. Leaves: **Ng5**. Joins: **-**. Key after: Nxd5, Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxe4 | threat | threat | 0.305 | 1 | Nxe4 Qxe4 Rxe4 Rxe4 Qc7 b4 axb4 |
| Ng5 | threat | near (delay) | 0.236 | 1 | Ng5 Qf6 Rxe4 Rxe4 Ncxe4 Qxf4 Rxf4 |
| Rxe4 | quiet | quiet | 0.144 | - | Rxe4 dxe4 Ng5 Rf8 Ncxe4 c5 Qf5 |
| Nxd5 | threat | threat | 0.091 | 2 | Nxd5 cxd5 Bxd5 Qf6 Rxe4 Qxf4 Rxf4 |
| Nd2 | quiet (delay) | quiet (delay) | - | 1 | Nd2 Kh8 Ncxe4 dxe4 Bxf7 |

Proposed (Claude): ok  # Ng5 is the slower order of Nxe4's threat (0.24 against 0.31).

Label: 

### 8. `anchor-1611917-35-lead3`

Black to move, ES 0.56. [If Black passes](https://lichess.org/analysis/standard/r1b1r1k1/p2nqppp/2p5/1p1p4/3Pn3/PBN1QN2/1PP3PP/4RRK1_w_-_-_1_16?color=black)

Verdict: threat -> threat. Key now: Ng5, Nxe4. Leaves: **Ng5**. Joins: **-**. Key after: Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxe4 | threat | threat | 0.330 | 1 | Nxe4 dxe4 Ng5 Rf8 Rxf7 Rxf7 Bxf7+ |
| Nxd5 | near (delay) | near (delay) | 0.260 | 1 | Nxd5 cxd5 Bxd5 Nb6 Qxe4 Nxd5 Qxd5 |
| Nd2 | near | near | 0.187 | - | Nd2 Nxd2 Qxd2 Qd8 Rxe8+ Qxe8 Nxd5 |
| Ng5 | threat | near (delay) | 0.165 | 1 | Ng5 Nxg5 Qxe7 Rxe7 Rxe7 Kf8 Ree1 |

Proposed (Claude): ok  # as lead2 (0.17 against 0.33).

Label: 

### 9. `anchor-1611917-35-lead4`

Black to move, ES 0.63. [If Black passes](https://lichess.org/analysis/standard/r1b1r1k1/pp1nqppp/2p5/3p4/3Pn3/1BN1QN2/PPP3PP/4RRK1_w_-_-_4_15?color=black)

Verdict: threat -> threat. Key now: Ng5, Nxe4. Leaves: **Ng5**. Joins: **-**. Key after: Nxe4.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Nxe4 | threat | threat | 0.423 | 1 | Nxe4 dxe4 Ng5 Rf8 Nxf7 Nf6 Rxf6 |
| Ng5 | threat | near (delay) | 0.227 | 1 | Ng5 Nxg5 Qxe7 Rxe7 Rxe7 Nf6 Re3 |
| Qf4 | near | near | 0.171 | - | Qf4 f5 Qxf5 Ndf6 Qf4 Be6 Nxe4 |
| Nd2 | quiet | quiet | 0.064 | - | Nd2 Nxd2 Qxe7 Rxe7 Rxe7 Nxf1 Re8+ |

Proposed (Claude): ok  # as lead2 (0.23 against 0.42).

Label: 

### 10. `anchor-1103236-24-lead1`

White to move, ES 0.32. [If White passes](https://lichess.org/analysis/standard/r1bq1rk1/ppn2ppp/4p3/2pP4/2P1pN2/2P5/P4PPP/R2QKB1R_b_KQ_-_2_12?color=white)

Verdict: none -> threat. Key now: -. Leaves: **-**. Joins: **g5**. Key after: g5.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| e5 | quiet | quiet | 0.083 | - | e5 Ne2 Ne8 Nc1 e3 Qe2 exf2+ |
| Qd6 | quiet | quiet | 0.043 | - | Qd6 Qd2 e5 Ne2 f5 f3 exf3 |
| b6 | quiet | quiet | 0.033 | - | b6 dxe6 Qf6 Qd2 Bxe6 Be2 Rad8 |
| Qf6 | quiet | quiet | 0.027 | - | Qf6 Qd2 Rd8 Rd1 Ne8 Be2 e5 |

Proposed (Claude): drop g5  # the one change I would not defend. g5 chases the knight off the guard of d5 and the search's new line (g5 Ne2) holds the pawn, but the engine does not rate g5 at all (not among its four lines, which cost 0.08 at most), and the old line (g5 Nh5) won the pawn back. Which equal defence the search returns decides the confirmation. Fix: confirm a search-only win against every equal defence (next round), see UAT.md.

Label: drop g5 # g5 is simply a blunder

### 11. `anchor-1913353-44-lead5`

White to move, ES 0.35. [If White passes](https://lichess.org/analysis/standard/r4rk1/1pqn1pbp/4p1p1/1PppPb2/8/P3PN2/1B2BPPP/R2Q1RK1_b_-_-_1_18?color=white)

Verdict: threat -> threat. Key now: Be4, Bg4, Bh8, Bxe5, Kh8, Nxe5, Qb8, Ra7, Rab8, Rac8, Rad8, Rae8, Rfb8, Rfc8, Rfd8, Rfe8, b6, c4, h6. Leaves: **Be4, Bg4, Bh8, Kh8, Qb8, Ra7, Rab8, Rac8, Rad8, Rae8, Rfb8, Rfc8, Rfd8, Rfe8, b6, c4, h6**. Joins: **-**. Key after: Bxe5, Nxe5. Asked now, not before (node cap).

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Bg4 | threat | quiet (delay) | 0.044 | 1 | Bg4 a4 c4 Ra2 Rfd8 Qa1 Bxf3 |
| c4 | threat | quiet (delay) | 0.044 | 1 | c4 a4 Bg4 Ba3 Bxf3 Bxf3 Nxe5 |
| Rfc8 | threat | quiet (delay) | 0.040 | 1 | Rfc8 a4 c4 Bc3 Nxe5 Nd4 Bd3 |
| Rfd8 | threat | quiet (delay) | 0.033 | 1 | Rfd8 Nh4 Bxe5 Bxe5 Nxe5 Nxf5 exf5 |
| Bxe5 | threat | threat | - | 1 | Bxe5 Nxe5 Nxe5 Bxe5 Qxe5 |
| Nxe5 | threat | threat | - | 1 | Nxe5 Nxe5 Bxe5 Bxe5 Qxe5 |
| Kh8 | threat | quiet (delay) | - | 1 | Kh8 Ng5 Bxe5 Bxe5+ Nxe5 |
| Rfe8 | threat | quiet (delay) | - | 1 | Rfe8 Ng5 Bxe5 Bxe5 Nxe5 |
| Rfb8 | threat | quiet (delay) | - | 1 | Rfb8 Ng5 Bxe5 Bxe5 Nxe5 |
| Rae8 | threat | quiet (delay) | - | 1 | Rae8 Ng5 Bxe5 Bxe5 Nxe5 |
| Rad8 | threat | quiet (delay) | - | 1 | Rad8 Ng5 Bxe5 Bxe5 Nxe5 |
| Rac8 | threat | quiet (delay) | - | 1 | Rac8 Ng5 Bxe5 Bxe5 Nxe5 |
| Rab8 | threat | quiet (delay) | - | 1 | Rab8 Ng5 Bxe5 Bxe5 Nxe5 |
| Ra7 | threat | quiet (delay) | - | 1 | Ra7 Ng5 Bxe5 Bxe5 Nxe5 |
| Bh8 | threat | quiet (delay) | - | 1 | Bh8 Ng5 Bxe5 Bxe5 Nxe5 |
| Qb8 | threat | quiet (delay) | - | 1 | Qb8 Ng5 Bxe5 Bxe5 Nxe5 |
| Be4 | threat | quiet (delay) | - | 1 | Be4 Ng5 Bxe5 Bxe5 Nxe5 |
| h6 | threat | quiet (delay) | - | 1 | h6 Nh4 Bxe5 Bxe5 Nxe5 |
| b6 | threat | quiet (delay) | - | 1 | b6 Ng5 Bxe5 Bxe5 Nxe5 |

Proposed (Claude): ok  # a new question: the old order hit the node cap here. The two captures on e5 are the key and the 17 waiting moves are their delays.

Label: 


## G3: every recorded key the mate tier changes

22 of 1,742 questions. Each entry reads from the rules before round 5 ("now") to the registry ("after"). Label each: `ok` when the key after the change is right, otherwise `keep <move>` for a move that leaves and is a threat of its own, and a comment after `#`. A move that left the wins altogether shows `-` or its engine reading under "after".

### 1. `seed-17`

White to move, ES 0.54. [If White passes](https://lichess.org/analysis/standard/4rr2/1pp3bk/p2p2pp/4q2n/8/3BBP1P/PPPQ4/1K1R2R1_b_-_-_1_24?color=white)

Verdict: threat -> threat. Key now: Kh8, Nf4, Qxb2#, Qxe3. Leaves: **Kh8, Nf4, Qxe3**. Joins: **-**. Key after: Qxb2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxb2# | threat | threat | 0.537 | 0 | Qxb2# |
| Nf4 | threat | near | 0.394 | 2 | Nf4 Qb4 Qxe3 Rxg6 Nxg6 h4 Kh8 |
| Kh8 | threat | near | 0.340 | 2 | Kh8 Qb4 Qxe3 Bxg6 Re5 Bd3 Nf4 |
| Kg8 | near (delay) | near | 0.272 | 1 | Kg8 Bc4+ Kh7 Bd4 Qxd4 Qxd4 Bxd4 |
| Re6 | quiet | quiet | - | 1 | Re6 Qc1 Rxf3 Rde1 |
| Rxf3 | quiet (smaller) | quiet (smaller) | - | - | Rxf3 |
| Qxe3 | threat | quiet (smaller) | - | - | Qxe3 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Qxe3 (a bishop) and Rxf3 are smaller threats, Nf4 and Kh8 ride on the mate.

Label: 

### 2. `seed-285`

White to move, ES 0.49. [If White passes](https://lichess.org/analysis/standard/r4rk1/pb1p2pp/1b4q1/2p1P3/3p1P2/1P1N4/P1PB2PP/R2Q1RK1_b_-_-_2_17?color=white)

Verdict: threat -> threat. Key now: Bxg2, Qxg2#, c4. Leaves: **Bxg2, c4**. Joins: **-**. Key after: Qxg2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg2# | threat | threat | 0.488 | 0 | Qxg2# |
| c4 | threat | near | 0.279 | 1 | c4 Ne1 c3 Bc1 d3+ Kh1 d2 |
| Rac8 | quiet | quiet | 0.044 | - | Rac8 Rf2 Be4 h3 h5 Be1 Bd8 |
| h5 | quiet | quiet | 0.030 | - | h5 Qe2 Rac8 a4 Bd8 f5 Rxf5 |
| Bxg2 | threat | quiet (smaller) | - | 1 | Bxg2 f5 Qc6 Rf2 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label: 

### 3. `seed-518`

White to move, ES 0.42. [If White passes](https://lichess.org/analysis/standard/1r6/1b6/4pp1k/pNp5/P1P2PKP/8/8/3r2R1_b_-_-_1_34?color=white)

Verdict: threat -> threat. Key now: Rg8+, Rxg1+, f5+. Leaves: **f5+**. Joins: **-**. Key after: Rg8+, Rxg1+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rg8+ | threat | threat | 0.420 | 0 | Rg8+ Kh3 Rdxg1 Kh2 Rh1# |
| Rxg1+ | threat | threat | 0.420 | 0 | Rxg1+ Kh3 Rbg8 Kh2 Rh1# |
| Rd3 | quiet | quiet | 0.420 | 5 | Rd3 h5 Rg8+ Kh4 Rxg1 Nd6 Rxd6 |
| f5+ | threat | near | 0.420 | 5 | f5+ Kg3 Rxg1+ Kf2 Rbg8 Nd6 R8g2+ |
| Bf3+ | quiet | quiet | - | 2 | Bf3+ Kxf3 Rxg1 Kf2 Rh1 |

Proposed (Claude): ok  # Rg8+ and Rxg1+ both mate in 3; f5+ wins a rook by the search and is the same attack a move slower (the engine gives it the mate too).

Label: 

### 4. `seed-708`

Black to move, ES 0.49. [If Black passes](https://lichess.org/analysis/standard/r7/ppR4p/4Bk2/3Ppp1R/3n3P/8/r4P2/5K2_w_-_-_4_35?color=black)

Verdict: threat -> threat. Key now: Rcxh7, Rf7+, Rh6#, Rhxh7, Rxb7. Leaves: **Rcxh7, Rf7+, Rhxh7, Rxb7**. Joins: **-**. Key after: Rh6#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rh6# | threat | threat | 0.487 | 0 | Rh6# |
| Rf7+ | threat | near (delay) | 0.487 | 0 | Rf7+ Kg6 Rg5+ Kh6 Rf6# |
| Rcxh7 | threat | quiet (smaller) | 0.040 | 2 | Rcxh7 e4 Rf7+ Ke5 Bxf5 Ra1+ Kg2 |
| Rxb7 | threat | quiet (smaller) | 0.025 | 2 | Rxb7 e4 Rf7+ Ke5 Bxf5 Ra1+ Kg2 |
| Rhxh7 | threat | quiet (smaller) | - | 2 | Rhxh7 Kg6 Rxb7 Nxe6 dxe6 |
| Bc8 | quiet | quiet | - | 1 | Bc8 Kg6 Bxb7 Kxh5 Bxa8 |
| Bf7 | quiet | quiet | - | 1 | Bf7 Rh8 Rxb7 Kg7 |
| Rd7 | quiet (delay) | quiet | - | 1 | Rd7 Kg6 Rdxh7 Nxe6 dxe6 |
| Kg2 | quiet (delay) | quiet | - | 1 | Kg2 Kg6 Rcxh7 Nxe6 dxe6 |
| Kg1 | quiet (delay) | quiet | - | 1 | Kg1 Kg6 Rcxh7 Nxe6 dxe6 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Rf7+ mates a move later: a delay. The three rook captures are smaller threats.

Label: 

### 5. `seed-1057`

Black to move, ES 0.51. [If Black passes](https://lichess.org/analysis/standard/r2qr1k1/p4p1p/b3p1pB/3p4/3Q4/2P5/P1P2PPP/R3R1K1_w_-_-_4_17?color=black)

Verdict: threat -> threat. Key now: Qg7#, Rxe6. Leaves: **Rxe6**. Joins: **-**. Key after: Qg7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qg7# | threat | threat | 0.514 | 0 | Qg7# |
| Rxe6 | threat | near | 0.412 | 4 | Rxe6 f6 Rxe8+ Qxe8 Qxf6 Qf7 Qxa6 |
| c4 | quiet | quiet | 0.139 | 1 | c4 f6 cxd5 e5 Qa4 Qd6 Rab1 |
| Bg7 | quiet | quiet | 0.044 | - | Bg7 Qb6 Qf6 Qd8 Re3 Qxf6 Bxf6 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label: 

### 6. `seed-1075`

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/2r2r1k/p1p3pp/1b3qB1/7Q/8/8/PP3PPP/R1B2RK1_w_-_-_5_19?color=black)

Verdict: threat -> threat. Key now: Bxh7, Qxh7#. Leaves: **Bxh7**. Joins: **-**. Key after: Qxh7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxh7# | threat | threat | 0.499 | 0 | Qxh7# |
| Bxh7 | threat | quiet (smaller) | 0.348 | - | Bxh7 Bxf2+ Kh1 Qh4 Bg6+ Qxh5 Bxh5 |
| Bc2 | quiet | quiet | 0.344 | - | Bc2 g6 Qe2 Rce8 Be3 Bd4 Rae1 |
| Bd3 | quiet | quiet | 0.332 | - | Bd3 g6 Qe2 Rce8 Be3 Qh4 g3 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Bxh7 is a smaller threat.

Label: 

### 7. `seed-1168`

White to move, ES 0.53. [If White passes](https://lichess.org/analysis/standard/1k1rr3/ppp5/2q5/2b2Q2/P1Np1PP1/1P1P3p/7P/1RR3K1_b_-_-_1_32?color=white)

Verdict: threat -> threat. Key now: Qg2#, Re5. Leaves: **Re5**. Joins: **-**. Key after: Qg2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qg2# | threat | threat | 0.530 | 0 | Qg2# |
| Re1+ | near | near | 0.530 | 1 | Re1+ Kf2 Qg2+ Kxe1 Bb4+ Rc3 dxc3 |
| Re2 | near (delay) | near | 0.504 | 3 | Re2 Qe4 Rxe4 Rf1 Re2 Rf2 Rxf2 |
| Re5 | threat | near | 0.469 | 4 | Re5 Rc2 Rxf5 Re1 Rg8 a5 Rxf4 |
| Rg8 | quiet | quiet | - | 1 | Rg8 Kf1 Qh1+ Kf2 Qxh2+ Kf1 |
| Rf8 | quiet | quiet | - | 1 | Rf8 Qe4 Qxe4 dxe4 Rxf4 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label: 

### 8. `seed-1184`

Black to move, ES 0.74. [If Black passes](https://lichess.org/analysis/standard/r1b3k1/pp1n2pp/2p1p3/3pPr2/4n1Q1/4P2P/PPPN1q2/R1BK1BR1_w_-_-_2_15?color=black)

Verdict: threat -> threat. Key now: Nxe4, Qxg7#. Leaves: **Nxe4**. Joins: **-**. Key after: Qxg7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg7# | threat | threat | 0.738 | 0 | Qxg7# |
| Nxe4 | threat | near (smaller) | 0.529 | 3 | Nxe4 Qxf1+ Rxf1 Rxf1+ Ke2 Nxe5 Qg3 |
| Be2 | near | near | 0.169 | - | Be2 Rg5 Qxe6+ Kh8 Rxg5 Nxg5 Qe7 |
| Bd3 | quiet | quiet | 0.064 | 1 | Bd3 Rg5 Qxe6+ Kh8 Rxg5 Nxg5 Qe7 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Nxe4 (a knight) is a smaller threat.

Label: 

### 9. `seed-1408`

White to move, ES 0.61. [If White passes](https://lichess.org/analysis/standard/r1b2r2/2p2pkp/pn4p1/1p2N3/3PNn2/PB4qP/1P3PP1/R3R1K1_b_-_-_1_23?color=white)

Verdict: threat -> threat. Key now: Nxh3+, Qxb3, Qxg2#. Leaves: **Nxh3+, Qxb3**. Joins: **-**. Key after: Qxg2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg2# | threat | threat | 0.613 | 0 | Qxg2# |
| Nxh3+ | threat | near | 0.549 | 2 | Nxh3+ Kh1 Qxb3 Rac1 Nd5 Rc6 Bf5 |
| Qxb3 | threat | near (smaller) | 0.545 | 3 | Qxb3 Rac1 Qd5 Rxc7 Qd8 Rxf7+ Rxf7 |
| Qh4 | quiet | quiet | 0.506 | - | Qh4 Nxf7 Rxf7 Bxf7 Kxf7 g3 Nxh3+ |
| Nxg2 | quiet (smaller) | quiet (smaller) | - | - | Nxg2 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Qxb3 (a bishop) is a smaller threat.

Label: 

### 10. `anchor-2227443-52`

White to move, ES 0.45. [If White passes](https://lichess.org/analysis/standard/r5k1/ppb2pp1/2pqr2p/3p4/1P1P2PP/P3PK2/4QP2/2RB1R2_b_-_-_2_27?color=white)

Verdict: threat -> threat. Key now: Qh2, Rf6+. Leaves: **Qh2**. Joins: **-**. Key after: Rf6+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rf6+ | threat | threat | 0.453 | 0 | Rf6+ Kg2 Qh2# |
| Qh2 | threat | near | 0.222 | 2 | Qh2 Qe1 Rae8 Rc3 Qh3+ Ke2 Qxg4+ |
| Rae8 | near | near | 0.217 | - | Rae8 Qe1 Qh2 Rc3 Qh3+ Ke2 Qxg4+ |
| c5 | near | near | 0.187 | - | c5 Qd2 cxd4 Qxd4 Bb6 Qd3 Qh2 |

Proposed (Claude): ok  # Rf6+ Kg2 Qh2# is mate in 2; Qh2 at once forces less (2) and is the slower idea.

Label: 

### 11. `anchor-419540-64`

White to move, ES 0.51. [If White passes](https://lichess.org/analysis/standard/4r3/5k2/2r2n2/4R1P1/p2P1Q2/2pq3P/PP6/K1R5_b_-_-_1_33?color=white)

Verdict: threat -> threat. Key now: Qxh3, cxb2+. Leaves: **Qxh3**. Joins: **-**. Key after: cxb2+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| cxb2+ | threat | threat | 0.508 | 0 | cxb2+ Kxb2 Rb8+ Rb5 Qxb5+ Ka1 Qb2# |
| Qd2 | near | near | 0.440 | - | Qd2 Qxd2 cxd2 Rb1 Rc1 a3 Rxe5 |
| Rxe5 | near | near | 0.388 | - | Rxe5 g6+ Kg7 bxc3 Re7 h4 Qe3 |
| a3 | near | near | 0.168 | - | a3 bxc3 Rb6 g6+ Kg7 Rc5 Re7 |
| Qxh3 | threat | quiet (smaller) | - | - | Qxh3 |

Proposed (Claude): ok  # owner's call. cxb2+ mates in 4 with checks all the way; Qxh3 takes a pawn and becomes a smaller threat (one point, the window goes on). See UAT.md: next to a mate in 2 or more, should a capture that pays stay a full answer?

Label: ok

### 12. `anchor-2227666-79`

Black to move, ES 0.50. [If Black passes](https://lichess.org/analysis/standard/3R4/1q2r1kp/5pp1/6P1/2PQ4/p4P2/P5KP/8_w_-_-_1_41?color=black)

Verdict: threat -> threat. Key now: Qxf6#, gxf6+. Leaves: **gxf6+**. Joins: **-**. Key after: Qxf6#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxf6# | threat | threat | 0.497 | 0 | Qxf6# |
| gxf6+ | threat | near (smaller) | 0.468 | 5 | gxf6+ Kf7 fxe7 Qxe7 Rd7 Qxd7 Qxd7+ |
| Kg3 | near | near | 0.266 | 1 | Kg3 Qc7+ f4 Qc6 Rd6 Qe4 gxf6+ |
| Qf4 | quiet | quiet | 0.076 | - | Qf4 Qb2+ Kg3 Rf7 c5 fxg5 Qxg5 |
| Rd6 | quiet | quiet | - | 1 | Rd6 Rf7 gxf6+ Kg8 Rd8+ Rf8 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. gxf6+ is a smaller threat.

Label: 

### 13. `anchor-1245890-53`

Black to move, ES 0.48. [If Black passes](https://lichess.org/analysis/standard/5k2/1p1Q2p1/nq2B1p1/p2pP1Pp/nb1P3P/5P2/1P5B/2N3K1_w_-_-_1_28?color=black)

Verdict: threat -> threat. Key now: Bxd5, Qc8+, Qf7#, Qxa4, Qxd5. Leaves: **Bxd5, Qc8+, Qxa4, Qxd5**. Joins: **-**. Key after: Qf7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qf7# | threat | threat | 0.484 | 0 | Qf7# |
| Qc8+ | threat | near (delay) | 0.484 | 0 | Qc8+ Ke7 Qd7+ Kf8 Qf7# |
| Ne2 | quiet | quiet | 0.329 | 1 | Ne2 Qc7 Qxa4 Bd2 Bd7 Nb4 e6 |
| Nd3 | quiet | quiet | 0.322 | 1 | Nd3 Qc7 Qxa4 Bd2 Qd7 Qxd7 Bxd7 |
| Nb3 | quiet | quiet | - | 1 | Nb3 Be7 Qxa4 Qxe6 Nxa5 |
| Qxd5 | threat | quiet (smaller) | - | - | Qxd5 |
| Bxd5 | threat | quiet (smaller) | - | - | Bxd5 |
| Qxa4 | threat | quiet (smaller) | - | - | Qxa4 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Qc8+ mates two moves later: a delay. The three captures are smaller threats.

Label: 

### 14. `anchor-2189450-89`

Black to move, ES 0.48. [If Black passes](https://lichess.org/analysis/standard/kr6/1p3R2/3P4/pQ6/6p1/PP6/2PK4/q7_w_-_-_11_46?color=black)

Verdict: threat -> threat. Key now: Qc5, Qxa5#. Leaves: **Qc5**. Joins: **-**. Key after: Qxa5#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxa5# | threat | threat | 0.476 | 0 | Qxa5# |
| Qc5 | threat | near | 0.458 | 8 | Qc5 Qf1 Rxf1 Rh8 d7 b5 Qc8+ |
| Rf4 | near | near | 0.380 | - | Rf4 Qxa3 Qb6 Rh8 Ra4 Qxa4 bxa4 |
| Qd5 | near | near | 0.248 | - | Qd5 Qg1 Qxa5+ Qa7 Qxa7+ Kxa7 d7 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label: 

### 15. `anchor-1934088-18`

White to move, ES 0.73. [If White passes](https://lichess.org/analysis/standard/rnb2rk1/ppp2ppp/5q2/3p4/4P1n1/1NNB4/PPP3PP/R1BQ2KR_b_-_-_4_10?color=white)

Verdict: threat -> threat. Key now: Qb6+, Qf2#. Leaves: **Qb6+**. Joins: **-**. Key after: Qf2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qf2# | threat | threat | 0.731 | 0 | Qf2# |
| Qb6+ | threat | near | 0.731 | 6 | Qb6+ Nd4 Qxd4+ Be3 Qxe3+ Kf1 Qf2# |
| d4 | near | near | 0.302 | 2 | d4 Qf3 dxc3 Qxf6 Nxf6 bxc3 Re8 |
| dxe4 | quiet | quiet | 0.122 | - | dxe4 Nxe4 Qb6+ Kf1 f5 Nec5 Nd7 |
| Nf2 | quiet | quiet | - | 1 | Nf2 Bg5 Nxd1 Bxf6 Nxb2 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Qb6+ wins the queen and mates later by the engine: the slower road.

Label: 

### 16. `anchor-948826-56`

White to move, ES 0.64. [If White passes](https://lichess.org/analysis/standard/r5k1/pp5p/6p1/5bQ1/P2B4/1R1n1P2/6PP/4rnK1_b_-_-_2_29?color=white)

Verdict: threat -> threat. Key now: Nd2#, Ne3#, Ng3#, h6. Leaves: **h6**. Joins: **-**. Key after: Nd2#, Ne3#, Ng3#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Ne3# | threat | threat | 0.643 | 0 | Ne3# |
| Ng3# | threat | threat | 0.643 | 0 | Ng3# |
| Nd2# | threat | threat | 0.643 | 0 | Nd2# |
| h6 | threat | near | 0.563 | 4 | h6 Rxd3 hxg5 Ra3 Nd2+ Kf2 Rae8 |
| Rd1 | quiet | quiet | - | 2 | Rd1 Rxd3 Rxd3 Kxf1 Rxd4 |
| Nc1 | quiet | quiet | - | 1 | Nc1 Rxb7 Ne3+ Kf2 Re2+ Kg1 Rxg2+ |
| Rae8 | quiet (delay) | quiet | - | 4 | Rae8 h3 Nd2+ Kh2 Nxb3 Bxa7 |

Proposed (Claude): ok  # three mates in 1 are the key; h6 (wins the queen) is not.

Label: 

### 17. `anchor-806020-59`

Black to move, ES 0.51. [If Black passes](https://lichess.org/analysis/standard/6k1/prp2ppp/8/8/8/3R2P1/PP2r2P/3K1R2_w_-_-_4_31?color=black)

Verdict: threat -> threat. Key now: Kxe2, Rd8+. Leaves: **Kxe2**. Joins: **-**. Key after: Rd8+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Rd8+ | threat | threat | 0.512 | 0 | Rd8+ Re8 Rxe8# |
| Kxe2 | threat | near (smaller) | 0.371 | 4 | Kxe2 Rxb2+ Ke3 Kf8 Rc1 g6 Rxc7 |
| Rd7 | near | near | 0.321 | 2 | Rd7 Re8 Rfxf7 Rxb2 Rxg7+ Kh8 Rxh7+ |
| Rf2 | quiet | quiet | 0.026 | - | Rf2 Re8 Rd7 f6 Rc2 Reb8 b3 |

Proposed (Claude): ok  # owner's call, the hardest of the sheet. Rd8+ Re8 Rxe8# is a back-rank mate in 2; Kxe2 takes a whole rook and becomes a smaller threat (one point, the window goes on). Same question as anchor-419540-64.

Label: ok # I'm ok with Kxe2 being a threat or no threat. 

### 18. `anchor-2227443-52-lead3`

White to move, ES 0.38. [If White passes](https://lichess.org/analysis/standard/r3r1k1/ppb2pp1/2pq3p/3p2n1/1P1Pb1P1/P3PN1P/3NQPK1/2RB1R2_b_-_-_6_24?color=white)

Verdict: threat -> threat. Key now: Nxf3, Qh2#. Leaves: **Nxf3**. Joins: **-**. Key after: Qh2#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qh2# | threat | threat | 0.376 | 0 | Qh2# |
| Nxf3 | threat | near | 0.329 | 8 | Nxf3 Rh1 Nxd2+ Kg1 Bxh1 f4 Nc4 |
| Bxf3+ | quiet | quiet | 0.141 | - | Bxf3+ Nxf3 Nxf3 Kxf3 Qh2 Qe1 Qxh3+ |
| f5 | quiet | quiet | 0.108 | - | f5 Nxe4 fxe4 Ne5 Rxe5 dxe5 Qxe5 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label: 

### 19. `anchor-1624870-60-lead4`

White to move, ES 0.54. [If White passes](https://lichess.org/analysis/standard/r1b4k/6pp/1pn3q1/3B4/5BP1/P3PK2/5P1P/3R2NR_b_-_-_6_27?color=white)

Verdict: threat -> threat. Key now: Bxg4+, Qxg4+. Leaves: **Bxg4+**. Joins: **-**. Key after: Qxg4+.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg4+ | threat | threat | 0.541 | 0 | Qxg4+ Ke4 Bf5# |
| Bxg4+ | threat | near (smaller) | 0.436 | 7 | Bxg4+ Kg2 Bxd1+ Bg3 Rd8 Bf3 Qc2 |
| Ne7 | near | near | 0.388 | 1 | Ne7 h3 Nxd5 Ne2 Bb7 Kg3 Qc6 |
| h5 | near | near | 0.330 | 1 | h5 Kg2 Qxg4+ Bg3 Qxd1 Bxc6 Ra5 |
| Rxa3 | quiet (smaller) | quiet (smaller) | - | 1 | Rxa3 h3 Qc2 Rf1 |
| Nb4 | quiet | quiet | - | 1 | Nb4 Bxa8 Bxg4+ Kg2 Bxd1+ Kf1 |
| Ra4 | quiet | quiet | - | 1 | Ra4 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Ne5+ | quiet | quiet | - | 1 | Ne5+ Ke2 Bxg4+ Ke1 Bxd1 Bxa8 |
| b5 | quiet | quiet | - | 1 | b5 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Ra5 | quiet | quiet | - | 1 | Ra5 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| h6 | quiet | quiet | - | 1 | h6 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Ra6 | quiet | quiet | - | 1 | Ra6 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Bd7 | quiet | quiet | - | 1 | Bd7 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Ra7 | quiet | quiet | - | 1 | Ra7 Ke2 Bxg4+ f3 Qc2+ Ke1 |
| Qe8 | quiet | quiet | - | 1 | Qe8 Rf1 Bxg4+ Kxg4 Qd7+ Kg3 Qxd5 |
| Nd8 | quiet | quiet | - | 1 | Nd8 Bxa8 Bxg4+ Kg2 Bxd1+ Kf1 |

Proposed (Claude): ok  # owner's call. Qxg4+ Ke4 Bf5# is mate in 2; Bxg4+ wins the exchange and more and becomes a smaller threat. Same question as anchor-419540-64.

Label: ok

### 20. `anchor-1121248-55-lead1`

Black to move, ES 0.46. [If Black passes](https://lichess.org/analysis/standard/4rrk1/pb3pp1/7B/2q2N2/6Q1/2P4P/PP4P1/R6K_w_-_-_3_28?color=black)

Verdict: threat -> threat. Key now: Bxg7, Ne7+, Qxg7#. Leaves: **Bxg7, Ne7+**. Joins: **-**. Key after: Qxg7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxg7# | threat | threat | 0.461 | 0 | Qxg7# |
| Ne7+ | threat | near (delay) | 0.461 | 0 | Ne7+ Rxe7 Qxg7# |
| b4 | near | near | 0.293 | - | b4 Qe5 Bxg7 Qxf5 Qxf5 Kxg7 Rd1 |
| Bxg7 | threat | near (smaller) | 0.282 | 3 | Bxg7 Qxf5 Qxf5 Kxg7 Qg4+ Kh7 Rd1 |
| Nxg7 | quiet (smaller) | quiet (smaller) | - | 1 | Nxg7 Re4 Qd7 Bc8 |
| Nd6 | quiet (delay) | quiet | - | 3 | Nd6 Qe5 Nxb7 Kh8 |
| Qg5 | quiet (delay) | quiet | - | 2 | Qg5 g6 Bxf8 Kxf8 |
| Nh4 | quiet | quiet | - | 1 | Nh4 Qe5 Nf5 Rd8 Bxg7 |
| h4 | quiet (delay) | quiet | - | 2 | h4 g6 Bxf8 Kxf8 |
| Nd4 | quiet | quiet | - | 1 | Nd4 Qe5 Nf5 Rd8 Bxg7 |
| c4 | quiet (delay) | quiet | - | 2 | c4 g6 Bxf8 Kxf8 |
| a4 | quiet (delay) | quiet | - | 2 | a4 g6 Bxf8 Kxf8 |
| Ng3 | quiet | quiet | - | 1 | Ng3 Qe5 Nh5 Rd8 Bxg7 |
| Qg3 | quiet | quiet | - | 1 | Qg3 Qe5 Qxe5 Rxe5 Nxg7 |
| Be3 | quiet (delay) | quiet | - | 2 | Be3 Bxg2+ Kxg2 Qd5+ Kg3 g6 |
| Ne3 | quiet | quiet | - | 1 | Ne3 Qe5 Nf5 Rd8 Bxg7 |
| a3 | quiet (delay) | quiet | - | 2 | a3 g6 Bxf8 Kxf8 |
| Kh2 | quiet | quiet | - | 1 | Kh2 Qe5+ Kh1 Rd8 Bxg7 |
| Rg1 | quiet (delay) | quiet | - | 2 | Rg1 g6 Bxf8 Kxf8 |
| Rf1 | quiet (delay) | quiet | - | 2 | Rf1 g6 Bxf8 Kxf8 |
| Rd1 | quiet (delay) | quiet | - | 2 | Rd1 g6 Bxf8 Kxf8 |
| Rc1 | quiet (delay) | quiet | - | 2 | Rc1 g6 Bxf8 Kxf8 |
| Rb1 | quiet (delay) | quiet | - | 2 | Rb1 g6 Bxf8 Kxf8 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. Ne7+ mates a move later: a delay. Bxg7 is a smaller threat.

Label: 

### 21. `anchor-2225980-33-lead4`

Black to move, ES 0.45. [If Black passes](https://lichess.org/analysis/standard/r1bq1rk1/p1p2pp1/1pn2b1p/3p4/3P4/P1N1PN1P/1PQ2PP1/RB2K2R_w_KQ_-_3_14?color=black)

Verdict: threat -> threat. Key now: Na2, Na4, Nb5, Nd1, Ne2, Ne5, Nxd5, Qh7#. Leaves: **Na2, Na4, Nb5, Nd1, Ne2, Ne5, Nxd5**. Joins: **-**. Key after: Qh7#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qh7# | threat | threat | 0.450 | 0 | Qh7# |
| Nxd5 | threat | near | 0.324 | 4 | Nxd5 g6 Qxc6 Be6 Nf4 Bd7 Qc2 |
| Ne2 | threat | near | 0.287 | 3 | Ne2 Re8 Qxc6 Ba6 Qc2 g6 Qd2 |
| Ne5 | threat | near | 0.282 | 3 | Ne5 g6 Nxc6 Qd6 Nb4 Bf5 Qd2 |
| Nb5 | threat | quiet | - | 3 | Nb5 Re8 Qxc6 Bd7 |
| Na4 | threat | quiet | - | 3 | Na4 Re8 Qxc6 Rb8 |
| Na2 | threat | quiet | - | 3 | Na2 Re8 Qxc6 Rb8 |
| Nd1 | threat | quiet | - | 3 | Nd1 Re8 Qxc6 Rb8 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer. The seven knight moves that each forced the c6 knight were full answers before (the review's example).

Label: 

### 22. `anchor-2189450-89-lead2`

Black to move, ES 0.47. [If Black passes](https://lichess.org/analysis/standard/kr6/1p3R2/3P4/pQ6/6p1/PP6/2PK4/q7_w_-_-_7_44?color=black)

Verdict: threat -> threat. Key now: Qc5, Qxa5#. Leaves: **Qc5**. Joins: **-**. Key after: Qxa5#.

| move | now | after | cost (ES) | forced material | line |
|---|---|---|---|---|---|
| Qxa5# | threat | threat | 0.469 | 0 | Qxa5# |
| Qc5 | threat | near | 0.469 | 8 | Qc5 Qf1 Rxf1 Rh8 Qxa5+ Kb8 d7 |
| Rf4 | near | near | 0.384 | - | Rf4 Qxa3 Qb6 Rh8 Ra4 Qxa4 bxa4 |
| Qb6 | quiet | quiet | 0.140 | - | Qb6 Qe5 d7 Qg5+ Kd1 Rd8 Qc7 |

Proposed (Claude): ok  # mate in 1: nothing else is a full answer.

Label:
