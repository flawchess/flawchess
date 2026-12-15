# Threat arrows overlay review (D-68 follow-up)

Positions where the owner disagrees with the threat arrows on the analysis board. The goal is to collect
enough of them to see the problem classes, then settle the rule changes as one decision round (D-69 on),
not one patch per position.

**Adding an example:** paste the analysis-board URL into chat with one line on what you think the threat
is (or "none"). Claude runs `scripts/threat_check/diagnose_position.py <url> --runs 3`, appends the entry
here and assigns it to a class.

**Batch collection:** paste raw lines into the Inbox below while browsing, one per position, and ask
Claude to process the inbox. Each processed line moves into Examples and is removed from the Inbox.

The overlay caches per position in the backend process, so what the board shows is one search; the
script's repeated runs show whether that answer was stable.

## Inbox (unprocessed)

|Position   |Correct   |False Alarms   |Misses   |Comment   |
|---|---|---|---|---|
|                                                                                                                                     |   |       |   |                                   |
|                                                                                                                                     |   |       |   |                                   |
|                                                                                                                                     |   |       |   |                                   |

## Problem classes

| Class | What goes wrong | Examples |
|---|---|---|
| A. Tempo move stands out | A pass gives the opponent a free move; a good developing move with it costs ~0.15 ES and can clear the engine test's stand-out bar (4th line + 0.15) when the 4th line is cheap. Borderline, so it flips run to run, and the overlay caches whichever side it landed on. The same noise sits at D-63's bar (an engine-only line next to a forced win). | 1, 5 (Rad8) |
| B. Parry + pre-existing capture | The material test credits a move that rescues the opponent's own hanging pieces with a capture that was already available. D-65 (parry) only applies to engine-test lines: `parry = win is None and ...` in `_grade_lines`. | 2 |
| C. The engine guard shields a delay | D-67's delay test fires (another win is never behind and sooner), but the move "passes the engine test on its own" and is exempt. A delayed version of a big win always costs a lot of ES, because it is the same win, so the guard protects exactly the moves the test is for. | 5 (Rfd8), 8 (b4) |
| D. Two wins make each other redundant | A check in front of a capture scores more "at once" than the capture, because the played-out captures run through the forced recapture. Each move then makes the other redundant (one by each D-67 test) and both stay. | 4 |
| E. Withdrawn | A quiet move that forces one pawn the engine barely values. The owner keeps it as a threat (2026-12-10), so D-55 step 2 stands. | 3 |
| F. Miss: a capture that wins material at once | The material test is absolute (a capture the player answers by taking something that was already loose nets zero), and the engine test asks for the stand-out margin, which a capture misses when other moves are as good. Owner, 2026-12-10: "A threat doesn't need to be clearly the strongest move." | 6, 11 (11 needed D-70: the captures cost 0.06, below D-69 rule 3's bar) |
| G. Miss: the side to move is in check | No pass exists, so nothing is graded and a capture next to the check (a fork) gets no arrow. Owner, 2026-12-10: still a threat, that it can be parried is no argument. | 7 |
| H. Miss: a paying capture below the material tier | A capture that pays on its own square forces its win, but a bigger forced win in the position makes it a rider (D-62, tier margin 1). It is a second target, not the same win. D-62 names this cost (`seed-699`) and the fix it left out (a static-exchange test). | 9 |
| J. False threat: a capture that unguards a bigger piece | A capture pays on its own square (D-70), but the capturing piece was the guard of something the player attacks, or stood in the line of such an attack. The count on one square does not see it. | 12 |
| I. Miss: a paying capture refuted inside the horizon | The capture pays on its square, and the player wins the material back by a tactic the search sees within the four plies. The same capture with another piece passes when that tactic lands one ply past the horizon. | 10 |
| K. False threat: a forced win refuted past the horizon | The material search forces a pawn on the last ply of its four, with a piece that is trapped on the next move. The mirror of class I: there the horizon hid a win, here it hides the loss. The engine rates the move at nothing. | 13 |
| L. Bug: a duplicated engine line switches the stand-out test off | The MultiPV search can return the same root move at two indices (the node limit lands inside an iteration). The duplicate is dropped, three lines remain, and the grader reads "fewer than four lines" as "few legal moves": baseline zero, so every line at the plain bar is a threat. Not a rule question. | 14 |
| M. False threat: an even trade in front of a win that was there | A capture that pays nothing on its square, then the capture another key move makes at once. D-67's "takes the same pieces sooner" does not fire because the other move does not take the traded piece; the trade clause was left out of D-67 (the owner kept three trade-first moves that took a defender). | 15, 19 (19: D-72's clause read the profile, whose line ended before the recapture) |
| N. False threat: the parry a move later (fixed, D-73) | The player can take a piece. A move that attacks something bigger first makes that capture too dear for one move, and the piece retreats on the next. The static count still sees the capture, so D-65 sees no parry, and the line costs nearly what the retreat costs: the rescue, not a threat of its own. | 16 |
| O. Withdrawn: the arrow holds up | The owner read no material win; Stockfish at depth 24 confirms one. Both rest on the same motif (dxe5 opens the d-file onto the knight on d7 and the queen behind it). The owner keeps both as threats (2026-12-11), no rule change. | 17, 18 (18 is also a parry: the knight the player can take steps away and forces a pawn) |

## Measurement of the candidate fixes (2026-12-10)

Report and spot-check sheet: `reports/threat-check/rule-candidates-2026-12-10.md`; script
`scripts/threat_check/measure_rules.py`. The six candidates are switches on `GraderRules`, off in the
registry at the time of the measurement.

| # | candidate | examples it fixes (3 live runs each) | earlier labels | recorded keys changed (of 1,740) |
|---|---|---|---|---|
| 1 | delay exempt only next to a win it costs at least as much as | 5 (Rfd8), 8 (b4): 3 of 3 each | unchanged | 23 (24 moves leave) |
| 2 | a move is never the delay of a move that takes its pieces later | 4 (Nd3+), together with 1: 3 of 3 | unchanged | 1 |
| 3 | a paying capture needs the plain bar | 6 (Qxc2): 3 of 3 | unchanged | 19 (19 captures join, 14 unclear questions become threat) |
| 4 | margin on D-63's bar | none | R5.19 lost | 4 to 6, all moves the engine rates above the forced win |
| 5 | a quiet parry that takes what was loose before | 2 (Ba5): 3 of 3 | unchanged | 2 |
| 6 | an engine line that plays a forced win later | none in these runs | R5.19 lost | 3 |

1, 2, 3 and 5 together: the owner's key in 21 of 21 example runs (7 before), R5 18 of 24 and first sheet
5 of 7 and 25 of 43 as before, 43 recorded keys change.

**In the registry since 2026-12-10 (D-69 in CONTEXT.md):** 1, 2, 3 and 5, plus the captures drawn when
the side to move is in check (example 7, overlay only, no recorded data). 4 is removed, 6 stays a variant
until O-O (example 1) shows again. Examples added to the inbox from here on are judged under these rules.
Still open for the owner: the spot-check of the 43 changed keys, and whether a second, smaller idea next
to a bigger win should leave the key (about ten of rule 1's 24 drops).

## Examples

### 1. O-O after 11.Be2 (class A)

- URL: `/analysis?game_id=3257948&ply=20`
- FEN: `r1b1k1nr/p1pp1ppp/5q2/1p6/2n2B2/P1NQP3/2P1BPPP/R3K2R b KQkq - 1 11`
- Shown: O-O, Bxc7. Owner: O-O is no threat.
- Diagnosis: Bxc7 is a forced pawn win (material test). O-O costs Black 0.154 / 0.169 / 0.156 ES in three
  fresh runs, graded `near` (bar 0.18 to 0.21), so the key there was Bxc7 alone. The served run put it
  over the bar. Its line (O-O c6 Nxb5 cxb5 Qe4+) is the Qe4+ fork a move later; Qe4+ itself is a forced
  win already, taken out of the key as a delay of Bxc7.
- Candidate fixes: an engine-test threat whose PV plays a forced-win move later is a delay of it (extend
  D-67 to engine lines); or a larger stand-out margin (blunt).

### 2. Ba5 after 15.Bxb6 (class B)

- URL: `/analysis?game_id=3257948&ply=28`
- FEN: `r4rk1/p2Q1ppp/bB3q1n/1p6/8/P1N1P3/2P1BPPP/R4RK1 b - - 0 15`
- Shown: Ba5. Owner: Ba5 is no threat ("It saves a piece, it's avoiding material loss, it doesn't
  threaten a material win", repeated in the 2026-12-10 inbox).
- Diagnosis: Black has two free captures (axb6, Qxc3). After a pass, Ba5 saves the bishop and defends c3
  (`_is_parry` is True), then Nxb5 wins the b5 pawn, which was already en prise. Every other White move
  leaves a piece hanging, so Ba5 is the only "forced" +1. Stable over runs.
- Candidate fixes: apply D-65 to forced wins too: a parry whose line only takes pieces that were already
  profitable targets before the move stays out of the key. Broader: no question (and no arrows) when the
  player has a profitable capture, which would also make D-65 unnecessary.

### 3. Nc4 after 5...Qf6 (class E, withdrawn: stays a threat)

- URL: `/analysis?game_id=3257948&ply=9`
- FEN: `r1b1k1nr/pppp1ppp/5q2/4n3/1b3B2/2N1P3/PPP2PPP/R2QKBNR w KQkq - 1 6`
- Shown: Nc4. Owner: no threat.
- Diagnosis: the material test's only win, one pawn (Nc4 and b2 falls: Nc4 Qd4 Qxd4 exd4 Nxb2). Stable
  over three runs. The engine does not value it: Nc4 costs 0.138 to 0.143 ES, Ng6 (a developing move)
  0.116 to 0.128, the fourth line 0.085 to 0.092. So the pass costs about 0.12 as a tempo and the pawn adds
  0.015. Not a delay, not a rider: the rule that lets it in is D-55 step 2 itself.
- Owner, 2026-12-10, after the diagnosis: "Ok that's fair, let's keep Nc4 as a threat here." No rule
  change.

### 4. Nd3+ next to Bxd2+ (class D)

- URL: `/analysis?game_id=3257948&ply=15`
- FEN: `r1b1k1nr/pppp1ppp/5q2/8/5B2/P1b1P3/1nPQNPPP/R3KB1R w KQkq - 0 9`
- Shown: Bxd2+, Nd3+. Owner: only Bxd2+.
- Diagnosis: both force 8. Nd3+ cxd3 Bxd2+ is the queen capture behind a knight check. Profiles:
  Bxd2+ `gains=(6, 8, 8, 8)`, captures d2 at ply 0 and a1 at ply 4; Nd3+ `gains=(8, 8, 8, 8)`, captures d2
  at ply 2 and a1 at ply 4. Bxd2+ makes Nd3+ redundant by "takes the same pieces sooner"; Nd3+ makes
  Bxd2+ redundant by "wins as much sooner", because its depth-0 number plays out cxd3 Bxd2+ Kxd2 Qxa1
  while Bxd2+ Kxd2 stops before the quiet check Nc4+. Mutual, so both stay. Stable over runs (in one run
  Nd3+ also stood out by 0.156 and would have been exempt as class C).
- Candidate fix: "takes the same pieces sooner" outranks "wins as much sooner": a move cannot be the
  delay of a move that takes its pieces later.

### 5. Rfd8 (and Rad8) next to Qxc3 (classes C and A)

- URL: `/analysis?game_id=3257948&ply=29`
- FEN: `r4rk1/3Q1ppp/bp3q1n/1p6/8/P1N1P3/2P1BPPP/R4RK1 w - - 0 16`
- Shown: Qxc3, Rfd8, in one of three runs also Rad8. Owner: Rfd8 is a tempo on the queen, only Qxc3 is a
  direct threat.
- Diagnosis: Qxc3 `gains=(3, 3, 3, 3)`, Rfd8 `gains=(0, 0, 0, 3)` with the c3 knight taken at ply 4, so
  the delay test fires. Rfd8 is exempt because it stands out on its own (0.45 ES against 0.11 to 0.15 for
  the fourth line). It costs less than Qxc3 in every run (0.453 / 0.456 / 0.464 against 0.487 / 0.492 /
  0.522). Rad8 forces nothing and is an engine-test line: D-63 asks for Qxc3's cost, and it passed once by
  0.002 (0.489 against 0.487), `near` in the other two runs.
- Candidate fixes: the delay exemption only for a move that costs at least as much ES as the win that
  makes it redundant (D-63's comparison instead of the fourth line). For Rad8: a margin on D-63's bar.

### 6. Qxc2 not shown (class F)

- URL: `/analysis?game_id=3257948&ply=31`
- FEN: `r4rk1/3Q1ppp/bp4qn/1p1N4/8/P3P3/2P1BPPP/R4RK1 w - - 2 17`
- Shown: nothing (verdict unclear in all three runs). Owner: Qxc2 is a threat.
- Diagnosis: no forced win: after Qxc2 White takes back on b5 (Bxb5 Bxb5 Qxb5), a pawn White could take
  anyway. Engine test: Qxc2 0.175 to 0.184, Kh8 0.165 to 0.187, Qg5 0.150 to 0.170, fourth line 0.09 to
  0.11, bar about 0.25. White to move wins the queen with Ne7+ (played in the game), and all three lines
  are moves that leave the fork; the pawn on c2 adds nothing over Kh8.
- Owner, 2026-12-10: "Kh8 and Qxc2 are about equal in eval (Kh8 slightly better), but Qxc2 still wins
  an immediate pawn. A threat doesn't need to be clearly the strongest move IMO." Claude's objection (the
  pawn comes back on b5) does not hold as a delta: b5 was loose before the pass too, so Qxc2 is the
  difference between a pawn up and level.
- Candidate fix: a capture with a static exchange above zero on its square (`capture_targets` of the
  position after the pass, here `c2: 1`) is a threat when its engine line costs the plain bar (0.15 ES),
  without the stand-out margin. The engine cost keeps out a poisoned capture. Qxc2 passes in all three
  runs; Kh8 and Qg5 stay `near`.

### 7. Nxf8 not shown, the side to move is in check (class G)

- URL: `/analysis?game_id=3257948&ply=34`
- FEN: `r4r1k/3Q1ppp/bp4Nn/1p6/8/P3P3/2P1BPPP/R4RK1 b - - 0 18`
- Shown: nothing. Owner: the knight threatens Nxf8.
- Diagnosis: Black is in check, so there is no pass and nothing is graded (D-55 step 1, D-68). Of the
  three legal moves two take the knight (hxg6, fxg6); Nxf8 only follows Kg8.
- Owner, 2026-12-10: "The opponent can eliminate the threat of Nxf8 by taking the knight with either
  pawn, but it's still a threat. If the opponent ignores the threat with Kg8, white wins an exchange with
  Nxf8." Claude agrees: no other arrow is withheld because the threat is easy to parry (Qxc3 in example 5
  is shown although the knight can step away). The obstacle is technical only: the position after a
  pass is illegal, so neither the engine nor the material search can run on it.
- Candidate fix, overlay only (the drill asks no question in check, D-55 step 1): in check, draw the
  captures with a static exchange above zero (`capture_targets` of the position after the pass, here
  `f8: 2` and `b5: 1`). No engine confirmation, so a poisoned capture would be drawn.

### 8. b4 next to Nc7+ (class C)

- URL: `/analysis?game_id=3257944&ply=18`
- FEN: `r2qk2r/1p1b1pp1/2n1pn1p/pNbp4/5B2/P2BPN2/1PP2PPP/R2Q1RK1 b kq - 3 10`
- Shown: Nc7+, b4. Owner: Nc7+ is the threat (a fork), b4 threatens nothing.
- Diagnosis: Nc7+ forces the exchange, `gains=(2, 2, 2, 2)`. b4 forces a pawn, `gains=(0, 0, 1, 1)`. The
  b7 pawn (b4 Bb6 Nd6+ Kf8 Nxb7) is only the defence that keeps the most material, not what b4 is about
  (owner: "I don't think b4 wins the b7 pawn"). Stockfish at depth 26: Black's best reply is axb4, then
  Nc7+ and Nxa8 (+3.4 after b4 against +3.9 for Nc7+ at once); after Be7 the same fork; only after Bb6
  does the b7 pawn fall. So b4 is the Nc7+ fork one move later. Within the
  tier (D-62, margin 1) and a delay by "wins as much sooner", but exempt: it stands out on its own (0.22
  to 0.24 ES against 0.04 to 0.06). It costs less than Nc7+ in every run (0.223 to 0.235 against 0.281 to
  0.288). Stable over runs.
- Candidate fix: as 5.

### 9. exd4 not shown next to exf4 (class H)

- URL: `/analysis?game_id=3257942&ply=9`
- FEN: `rnbqk2r/ppp1ppbp/5np1/4p3/3P1B2/2N5/PPP2PPP/R2QKBNR w KQkq - 0 6`
- Shown: exf4. Owner: exd4 too ("dxf4 is better, but dxd4 also wins a pawn"; the pawn stands on e5).
- Diagnosis: paying captures after the pass `f4: 3`, `d4: 1`. The material search forces both: exf4 3,
  exd4 1 (also Qxd4 1 and Bg4 1). With a win of 3 in the position the tier (D-62, margin 1) keeps only
  wins of 2 or more, so exd4 is a rider, graded `near`. The engine plays no part: exd4 costs 0.37 ES
  (exf4 0.42). Stable over three runs. ES before 0.55 to 0.57, inside the question band.

### 10. Nxe5 not shown next to Bxe5 (class I)

- URL: `/analysis?game_id=3257942&ply=13`
- FEN: `rnb1k2r/ppp1ppbp/6p1/4P3/5Bn1/2N5/PPP2PPP/3RKBNR w Kkq - 1 8`
- Shown: Bxe5. Owner: Nxe5 too ("both are probably blunders because black should rather defend").
- Diagnosis: one paying target, `e5: 1`. Bxe5 forces 1 (Bxe5 Bxe5 Nxe5 Nd5), Nxe5 forces 0 (Nxe5 Nd5 Kf8
  Nxc7). Both run into Nd5 and the fork on c7; after Nxe5 the pawn falls at line ply 3, after Bxe5 the
  line ends on Nd5, one ply before it. So the key tells the two apart by the horizon only. Neither is
  among the engine's four lines (c6 0.31, O-O 0.29, Nc6 0.29, Be6 0.20 to 0.23): it guards c7 first.
  Stable over three runs. ES before 0.79 to 0.80, outside the question band: overlay only.

### 11. Bxc2, Bxe5, Nxe5 not shown, the player has a bigger capture (class F)

- URL: `/analysis?game_id=3257942&ply=17`
- FEN: `rn3rk1/ppN1ppbp/6p1/4Pb2/5Bn1/8/PPP2PPP/3RKBNR w K - 1 10`
- Shown: nothing (verdict none in all three runs). Owner: all three captures ("win material short term
  but are bad moves since black should defend").
- Diagnosis: the player's own paying capture is `a8: 5` (Nxa8); the opponent's after the pass are
  `e5: 1` and `c2: 1`. The material search nets each capture against Nxa8, which White had before the
  pass too: Bxc2 -1, Bxe5 -1, Nxe5 -3. Engine: Bxc2 0.06, Bxe5 0.07, Nxe5 0.06 ES, the costliest line is
  the parry Nc6 at 0.11 to 0.13, so D-69 rule 3's bar (0.15) is not reached. ES before 0.80, the flat
  part of the curve and outside the question band: overlay only.

### 12. exf4 shown, it drops the bishop the pawn guarded (class J)

- URL: `/analysis?game_id=3257942&ply=63`
- FEN: `6k1/pR5p/5pp1/4p3/2Kb1P2/3P3P/P1R3P1/3r4 w - - 0 33`
- Shown (D-70 as first built): exf4 solid, a pawn-sized threat. Owner: "exf4 is shown as a threat to
  win a pawn, even if it drops a bishop (which the capturing pawn no longer defends). Is this
  intentional?" No.
- Diagnosis: `capture_move_gain` counts the exchange on f4 only (+1: the pawn is loose). The e5 pawn is
  the only guard of the bishop on d4, which the king attacks, so Kxd4 follows and the capture loses a
  bishop for a pawn. The material search says so (no forced win), the engine lines too (exf4 is not
  among them); D-70 took a paying capture without either.
- Fix (D-70 rule 2, same day): what a capture leaves newly en prise comes off its size. The player's
  best paying capture after it, on any square but the capture's own, above their best one before the
  pass. Here 1 - 3: no threat, nothing drawn. Example 11 keeps its three captures: Nxa8 was there
  before the pass, so it comes off nothing. A refutation by a tactic (a fork, a discovered attack) is
  still not seen, as agreed: only what the capture itself gives up.

### 13. Nxf6+ shown, the pawn it "wins" costs the bishop (class K)

- URL: `/analysis?game_id=3257851&ply=28`
- FEN: `2rq1rk1/2pb1ppp/p2bpn2/1p2n3/1P2N3/P2P2PP/1B1NPPB1/2RQ1RK1 b - - 7 15`
- Shown: Nxf6+. Owner: "I don't think Nxf6 wins material."
- Diagnosis: the material test's only win, one pawn: Nxf6+ gxf6 Bb7 Rb8 Bxa6 (the knight trade opens the
  g2 bishop's diagonal, Bb7 hits the rook and a6; after Qxf6 the same). Stable over three runs. The line
  ends on Bxa6, the last of its four plies. One move later Rb6 traps the bishop (b7 and c8 are covered,
  b5 is guarded), so the pawn costs a piece for two pawns. Stockfish at depth 24: after Bxa6 Black is
  better (-1.2 after gxf6, -1.8 after Qxf6, White's view); after Nxf6+ Qxf6 it plays d4 (+1.9) and calls
  Bb7 a mistake (+0.5). The engine test agrees: Nxf6+ costs Black 0.008 to 0.021 ES, less than the
  quiet Nc5 (0.06 to 0.08). No paying capture (`pays=0`), so D-70 plays no part.
- Not D-70's case ("included even if punished by stronger replies"): a paying capture takes something
  on the next move, for the player to see and judge. Here nothing is taken until ply 4, and what is
  taken does not stay won.
- Candidate fixes: (a) confirm a win the search alone found one step deeper: from the end of its line,
  the defender to move, the same material search; a win the defender forces back in full is none. Here
  Rb6 forces the pawn back (0.1 s); Nc7+ of example 8 forces nothing back. Built as a switch,
  measured in round 3 below and taken (D-72). (b) An engine veto: a
  search-only win among the engine's lines that costs under 0.05 ES is no threat. 12 of those 302 in
  the recordings; it only sees wins the engine lists.

### 14. e4, Qc1, Rc1 shown, a duplicated engine line (class L, a bug)

- URL: `/analysis?game_id=3257851&ply=46`
- FEN: `5rk1/1q3ppp/p2pp1n1/1p6/1P1B4/P1RPP1PP/3Q1P2/6K1 b - - 3 24`
- Shown: e4, Qc1, Rc1. Owner: "None of these are threats."
- Diagnosis: the rules agree with the owner. Three fresh runs: verdict unclear, nothing drawn. The four
  lines (e4, Qc2, Qc1, Rc1) cost 0.27 to 0.30 ES each and none stands out. They cost that much because
  Black to move wins the bishop with e5 (-4.1), and each of them deals with it: the "any move is good
  because the player needed their own move" case the stand-out test exists for.
- What the board showed was a search that returned one root move twice. `_select_final_infos` takes
  the last exact line per MultiPV index; when the node limit lands inside an iteration, the indices
  come from two iterations and a move that changed rank appears at two of them, another is lost.
  `_distinct_first_moves` drops the duplicate, three lines remain, and `_standout_baseline` returns
  zero for fewer than four lines (meant for positions with few legal moves). Every line at 0.15 or
  more is then a threat.
- Reproduced: plies 44 to 46 replayed 60 times with the two searches at once, as the overlay runs them:
  5 of 60 searches at ply 46 held a duplicate and gave verdict threat with three arrows (Qc2 Qc1 Rc1,
  e4 Qc2 Rc1, Qc2 e4 Rc2). A constructed duplicate of e4 in Qc2's place gives e4, Qc1, Rc1, the owner's
  three. The served search itself is gone (only its result is cached), so that it was this is inferred.
- Size: 130 of the 1,740 recorded questions (7.5%) hold a duplicated line. With the last remaining line
  as the baseline instead of zero, 15 change: 14 from threat to unclear (seed-77, seed-85, seed-294,
  seed-660, seed-1266, anchor-1634163-17, anchor-1911960-34 and seven lead-ins) and one key loses a
  move (seed-1318: Nc3). So the drill's recorded keys carry it too, not only the overlay.
- Fix (built 2026-12-11, D-71): at the source, `EnginePool.analyse_multipv_lines` (Threat Check is its
  only caller) takes the lines of the last iteration every index finished, so the four lines are four
  moves at one depth. In the grader as a net: fewer distinct lines than the rank in a position with at
  least that many legal moves measures against the last line, not against zero.

### 15. Bxg1 shown next to dxe4 and Nxe4, a trade in front of the same pawn (class M)

- URL: `/analysis?game_id=3252408&ply=25`
- FEN: `rn1q1rk1/bp3ppp/p4n2/3p4/4P3/1N6/PPPPQ1PP/R1B1K1NR w KQ - 3 14`
- Shown: Nxe4, dxe4, Bxg1. Owner: "The knight is protected, seems to be a trade."
- Diagnosis: the one paying target is `e4: 1`. All three moves force that pawn: dxe4 and Nxe4 take it at
  once, Bxg1 after the trade (Bxg1 Rxg1 dxe4; `pays=0` on g1). The profiles are equal,
  `gains=(1, 1, 1, 1)`, because the played-out captures of depth 0 run through Rxg1 and dxe4, so "wins
  as much sooner" does not fire. "Takes the same pieces sooner" asks that the other move take every
  piece of this one, and dxe4 does not take the knight. The knight on g1 does not guard e4, so the
  trade removes nothing. Bxg1 is outside the engine's four lines; Stockfish at depth 24 has it 1.3
  worse for Black than dxe4 (-2.9 against -4.1, White's view). Stable over three runs.
- History: D-67's draft had this clause ("same capture after a trade") and the owner rejected it where
  it fired on a capture of the defender (R5.11 Bxc3+, R5.14 Bxc6+, R5.15 Nxe3). A version with an
  exception for a traded-off defender fitted all four trade labels and was not taken (a third clause).
  This example is a fifth label on its side.
- Candidate fix: a win that starts with a capture and then takes what another key win takes sooner is a
  delay of it, unless the piece it took first guarded that target. Built as a switch, measured in
  round 3 below and taken (D-72). The estimate before the build, after the fact on the registry's keys: 26 key moves leave in 23 of 1,740 questions; R5.11, R5.14 and R5.15 are untouched
  and Rxe7 in first sheet 27 (`seed-463`) leaves, as its label asked. Without the exception: 30 moves in
  27 questions, and the three "keep" labels break. One pair points at each other
  (anchor-1915286-21-lead4: exf6 and Qxd8+), which the built rule settles as D-67 does
  (`_redundant_next_to_a_win_that_stays`).

### 16. Bc7 shown, the knight's rescue behind an attack on the queen (class N)

- URL: `/analysis?game_id=3252409&ply=18`
- FEN: `r1bq1rk1/3nppbp/2p2np1/pN1p4/3P1B2/P2BPN2/1PPQ1PPP/2KR3R b - - 0 10`
- Shown: Bc7. Owner: "Bc7 attacks the queen on d8, but it can just move to e8."
- Diagnosis: White has just played Nxb5 and Black can take the knight (`b5: 2`). After a pass the
  engine's lines are the retreat Nc3 at 0.38 to 0.39 ES (a parry, quiet), Bc7 at 0.34 to 0.36, Nc7 at
  0.10 to 0.13 (a parry) and a fourth line at 0.05 to 0.09. Bc7's line is Bc7 Qe8 Nc3: cxb5 would lose
  the queen to Bxd8, so the queen steps aside and the knight retreats a move later. By the static count
  the capture on b5 is still there after Bc7, so D-65 sees no parry, and the line stands out against a
  fourth line that saves nothing. No forced win, no paying capture. Stockfish at depth 24, after the
  pass (White's view): Nc3 +1.1, Bc7 +0.6, so Bc7 is the worse way to save the knight. Stable over three
  runs. ES before 0.78 to 0.80, outside the question band: overlay only.
- Candidate fix: an engine line that plays a parry on the opponent's next move, and costs less than a
  parry played at once, is a parry itself. Built as a switch (`parry_a_move_later`), measured in round
  4 below.

### 17. Nxe4 shown, the owner reads a trade (class O, withdrawn: stays a threat)

- URL: `/analysis?game_id=3252409&ply=28`
- FEN: `r2q1rk1/1b1n2bp/5pp1/pB1pp3/3Pn2P/P3P3/1PPNQPPB/2KR3R b - - 1 15`
- Shown: Nxe4. Owner: "Seems to be just a trade."
- Diagnosis: the knight on e4 is guarded by the d5 pawn in name only. Nxe4 dxe4 opens the d-file, and
  dxe5 then hits the knight on d7, which is pinned to the queen and attacked twice (Bb5, Rd1).
  Stockfish at depth 24, after the pass (White's view): Nxe4 +2.5, the next move (h5) -1.8; Nxe4 dxe4
  dxe5 is +4.7, so Black's best reply is to leave the knight (Nxe4 Qe7 Bxd7 Qxd7 Nc5). The material
  search forces one pawn within its four plies (Nxe4 dxe4 Bxd7 Qxd7 dxe5), which understates it; the
  engine line costs 0.42 to 0.43 ES against 0.07 to 0.11 for the next. Stable over three runs. ES
  before 0.73, inside the question band. In the game Black played 15...f5, a second guard for e4.
- Claude: the arrow is right, and it is the biggest threat of the position (a piece).
- Owner, 2026-12-11, after the diagnosis: "ok keep both as threats" (17 and 18). No rule change.

### 18. Nd6 shown, the knight the player can take steps away and forces a pawn (class O, withdrawn: stays a threat)

- URL: `/analysis?game_id=3252409&ply=30`
- FEN: `r2q1rk1/1b1n2bp/6p1/pB1ppp2/3PN2P/P3P3/1PP1QPPB/2KR3R b - - 0 16`
- Shown: Nd6. Owner: "Nd6 doesn't seem to win material."
- Diagnosis: White has just played Nxe4 and Black can take back (`e4: 3`, `h4: 1`). After a pass all
  four engine lines move the knight: Nd6 0.43 to 0.44 ES, Nc3 0.41 to 0.43, Ng5 0.40 to 0.41, Nd2 0.37.
  Nc3, Ng5 and Nd2 are parries (D-65, quiet). Nd6 steps away too, and the material search has it force
  a pawn: `gains=(0, 1, 1, 1)`, Nd6 Qb8 Nxb7 Qxb7 Bxd7 Qxd7 dxe5. The e5 pawn falls once the knight on
  d7 is traded off, the d-file motif of example 17. `parry_forced` (D-69) only takes out a parry that
  then takes what was loose before, and e5 was not (no paying capture after the pass). Stockfish at
  depth 24, after the pass (White's view): Nd6 +4.0 to +4.2, Bxd7 +3.7, Nc3 +3.1 to +3.3, Ng5 +2.9 to
  +3.3. So the pawn is real: Nd6 is about 0.9 better than a plain retreat. Stable over three runs. ES
  before 0.68, inside the question band.
- Claude: a threat by the rules as decided ("a retreat that wins something new stays a threat"). The
  open question is not whether Nd6 wins the pawn but whether a move of the piece the player can take
  should be an arrow when it wins less than that piece is worth. A narrow rule would not clear the
  board: with Nd6 out, Bxd7 takes its place (a forced pawn too, today a delay of Nd6: Bxd7 fxe4 Be6+
  Kh8 Bxe5). Only "no arrows while the player can take a piece" would, and D-70 decided against netting
  a threat against the player's own capture (example 11). It is the fourth position of this kind (the
  D-65 report, 2, 16, 18): each time the opponent has just captured and the player's recapture is
  pending.
- Owner, 2026-12-11, after the diagnosis: "ok keep both as threats" (17 and 18). No rule change, so
  "a retreat that wins something new stays a threat" (`parry_forced`, D-69) stands.

### 19. gxh5 shown next to Bxb2+ and Qxf2, a pawn trade in front of the same pawn (class M)

- URL: `/analysis?game_id=3252409&ply=37`
- FEN: `r4rk1/1b5p/5qp1/pB1pb2P/4p3/P3P3/1PP1QPP1/2KR3R w - - 1 20`
- Shown: Bxb2+, gxh5, Qxf2. Owner: Bxb2+ and Qxf2; "h5 is protected".
- Diagnosis: the paying targets after the pass are `b2: 1` and `f2: 1`. Forced wins: Bxb2+ 2 (b2 at
  ply 0, h5 at ply 2), Qxf2 1, gxh5 1 with `gains=(1, 1, 1, 1)`, `captures=(h5 at ply 0)` and `pays=0`
  on h5. The search's line is gxh5 Qxh5 Bxb2+: a pawn for a pawn, then the pawn Bxb2+ takes at once.
  D-72's trade clause reads what a win takes after its first capture off the profile, and the profile
  lists h5 alone: not taking back loses a pawn just as taking back and losing b2 does, so the shortest
  line ends before the recapture. With nothing after the first capture the clause never fires. gxh5 is
  outside the engine's four lines (Bxb2+ 0.16 to 0.18 ES, the rest 0.07 or less). Stockfish at depth
  24, after the pass (Black's view): Bxb2+ +7.0, g5 +4.0, Qxf2 +3.6, gxh5 +3.1, less than a quiet move.
  Stable over three runs. ES before 0.27 to 0.28, below the question band: overlay only.
- Candidate fix: a first capture that pays nothing on its square is a trade, and what it takes after
  it is read off the search's own line (where the defender takes back). Built as a switch
  (`trade_reads_line`), measured in round 4 below.

## Round 2 (2026-12-11): the drill asks for the biggest threat (D-70)

Owner: "threats to gain material should be included, even if they are punished by stronger replies";
"the ignorable threats should still be shown and included in drills, because the player needs to take
them into consideration and decide deliberately whether to respond or ignore them"; "we still also want
to include threats which threaten tactics like forks, pins". Of three readings of the task (the biggest
threat, any threat that wins material short term, the engine's strongest move that happens to win
material) the owner chose the first.

**In the registry since 2026-12-11 (D-70 in CONTEXT.md):** a capture that pays on its own square after
the pass (the static exchange with the capturing piece going first) is a threat, with no engine bar and
not netted against the player's own captures. Its size is what it takes there, minus what it leaves
newly en prise (example 12). Forced wins and paying captures share one tier (margin 1), with one guard:
a capture the search does not call a forced win sets no tier for the forced wins. A paying capture
below the tier is a smaller threat, drawn translucent on the analysis board. In the drill an arrow on it
scores 1 point instead of 3 and the sequence goes on (owner, 2026-12-11). The material search (forks, pins, mates) and the
engine test are unchanged.

Checked in the running app (analysis board, game 3257942): ply 9 draws exf4 solid with exd4 and Qxd4
translucent, ply 13 draws Bxe5 and Nxe5, ply 17 draws Bxc2, Bxe5 and Nxe5, ply 63 draws nothing.

### Measured (`scripts/threat_check/measure_rules.py`, D-70 against the rules before it)

| reading | before | D-70 |
|---|---|---|
| recorded questions: threat / unclear / none (of 1,740) | 893 / 141 / 706 | 931 / 132 / 677 |
| questions whose key changes | | 93 (97 moves join, 9 leave) |
| questions with a smaller threat | 0 | 121 (1.2 arrows each, at most 5) |
| mean key size | 1.30 | 1.34 |
| anchors whose game reply is in the key (of 363) | 83 | 86 |
| first sheet, verdict equal to the label (of 43) | 25 | 28 |
| first sheet, named keys (of 7) | 5 | 5 |
| second sheet R5, key equal to the owner's (of 24) | 18 | 16 |

Numbers with the subtraction of example 12 and the guard in. The guard alone changes 3 keys
(seed-1109: Bxe4 back next to Bxf4; seed-17: Re6 back; anchor-1616376-34: Bxc2 back next to Rxb8) and
no label. Without it: 937 / 132 / 671, 108 keys, 126 questions with
a smaller threat, R5 14 of 24. The subtraction alone changes 19 keys (16 moves leave, 6 questions turn
from threat to none) and brings R5.20 (dxe4) and R5.21 (Bxe4) back to the owner's key: both captures
gave up as much as they took.

Of the 97 moves that join a key, 90 are captures the search does not force (44 of them outside the
engine's four lines) and 7 are forced wins that were riders or delays.

The two R5 keys that no longer match: in R5.24 Bxh2 joins, a capture the sheet never listed, so the
label "ok" was given on other moves. R5.22 is a real change: Nxa1 takes a rook (5 on its square, 4 by
the search), so the three captures of a minor piece (Rxc8, Bxc8, Bxd3), which the owner's key held, are
smaller threats now.

### The 6 questions that lose a key move (spot-check)

| item | key before | key now | smaller | why |
|---|---|---|---|---|
| [seed-702](https://lichess.org/analysis/standard/1rbq1rk1/2p2pp1/p1pb1n1p/3pN1B1/3P4/2P5/PP3PPP/RN1Q1RK1_w_-_-_0_12) | Bxe5, hxg5 | hxg5 | Rxb2 | hxg5 takes 3 on its square (2 by the search), so the forced pawn Bxe5 is a rider |
| [anchor-411320-51](https://lichess.org/analysis/standard/2r3k1/p4ppp/1P6/3pr3/4n3/4P1PP/PP3P2/2R2RK1_b_-_-_0_26) | Rxc8+, bxa7 | Rxc8+ | bxa7 | the rook next to a pawn |
| [anchor-958775-24](https://lichess.org/analysis/standard/r2qr1k1/1p3ppp/p4n2/2bpN3/8/2NP4/PPP2PPP/R2Q1RK1_w_-_-_1_13) | Bxf2+, Rxe5, d4 | Rxe5, d4 | | Rxe5 takes 3 on its square (1 by the search) |
| [anchor-426296-57](https://lichess.org/analysis/standard/r5k1/4r1pp/p7/1b1p4/1R1Q4/2n1B3/2P3PP/4K3_b_-_-_8_29) | Qxc3, Rb3 | Qxc3 | | Qxc3 takes 3 on its square (1 by the search) |
| [anchor-1905183-40-lead3](https://lichess.org/analysis/standard/r3r1k1/pp3ppp/5n2/2pP4/2P5/2P5/P4PPP/R1B1R1K1_w_-_-_1_18) | Nxd5, Rxe1#, b5 | Rxe1# | | the mate takes a rook, which sets the tier; a mate that takes nothing sets none (D-62) |
| [anchor-1893116-54-lead1](https://lichess.org/analysis/standard/2N2rk1/p2p1ppp/b7/3P4/1p6/1P1N4/P1n2PPP/R5K1_w_-_-_1_27) | Bxc8, Bxd3, Nxa1, Rxc8 | Nxa1 | Bxc8, Bxd3, Rxc8 | R5.22, see above |

Links open the question position (the player to move); the arrows are the other side's moves after a pass.

### Open for the owner

1. **A mate next to a material win.** Under "the biggest threat" a forced mate should outrank a pawn;
   D-62 lets a mate set no tier, so both are accepted today (a mate that takes a piece sets one by its
   capture, see anchor-1905183-40-lead3).
2. **The copy** for the new cases: "Bxf7+ is a threat, but there was a bigger one: Qxf7#." (solution),
   "The opponent threatened Bxf7+, taking material." (a key capture the search does not confirm), "A
   threat, but not the biggest (+1)" (the grade line during the drill) and "Every move answered, but a
   bigger threat was missed" (headline of a sequence that ran to its end with one).
3. The spot-check of round 1 is still open (43 changed keys of D-69).

Settled 2026-12-11: an arrow on a smaller threat scores 1 point (a threat scores 3) and the sequence
goes on. A capture the search does not confirm sets no tier for the forced wins (the guard; it was 3 of
1,740 questions: seed-1109, seed-17, anchor-1616376-34).

## Round 3 (2026-12-11): examples 13 to 15

Three positions, three causes. Report and the two spot-check sheets:
`reports/threat-check/rule-candidates-2026-12-11.md`; `scripts/threat_check/measure_rules.py` prints the
tables and, with `--sheet "<variant>"`, a sheet.

**In the registry since 2026-12-11 (D-71 in CONTEXT.md), the bug of example 14:**
`EnginePool.analyse_multipv_lines` returns the lines of the last iteration every MultiPV index finished
(`engine._select_complete_iteration_infos`), so the four lines are four moves at one depth. Below it, as
a net, `_standout_baseline` measures against the last line there is when a line is missing in a position
with four or more legal moves; zero is left for positions with fewer legal moves. Checked live on
example 14 (plies 44 to 46 replayed 60 times, both searches at once): 5 of 60 drew three arrows before,
60 of 60 give unclear and draw nothing now. On the recordings: threat 931 to 917, unclear 132 to 146,
none 677 as before (14 questions from threat to unclear, one key loses a move), anchors with the game
reply in the key 86 to 85, no label changes. The overlay's cache is per backend process: positions
visited before a restart keep their old arrows until then.

**Two rules, taken on 2026-12-11 (D-72 in CONTEXT.md)** without the spot-check sheets (owner: "can
you enable the switches now?"). Measured as candidates against the registry with the fix:

| # | rule | switch | example it fixes | keys changed (of 1,740) | labels |
|---|---|---|---|---|---|
| T | trade first, then what another win takes sooner, is a delay unless the traded piece guarded the target | `trade_first_delay` | 15 (Bxg1 leaves, dxe4 and Nxe4 stay) | 16 (16 moves leave, 1 joins) | named keys 5 to 6 of 7 (`seed-463`: Rxe7 leaves); R5 16 of 24 and verdicts 28 of 43 as before; R5.11, R5.14, R5.15 keep their trade-first move |
| C | a search-only win is confirmed one step deeper: the defender's material search from the end of its line | `confirm_search_wins` | 13 (Nxf6+ leaves, verdict none) | 7 as a candidate, 4 as taken (see below) | none change |

**C was taken with one exemption** (`confirm_spares_engine_lines`): a win whose engine line costs the
player the plain bar (THREAT_ES_DROP) is not looked at. As a candidate C undid D-70's guard at
`seed-1109`: the search ends Bxe4's line with a knight taking a pawn into a pin, f3 wins it back, and
Bxe4 left the key although it is the engine's first line by a wide margin (Stockfish depth 24: -3.4,
the next move -2.6). C tests the search's own line, and its last move can be a greedy capture nobody
would play. Three of the seven keys stay for that reason: `seed-378` Qh6+, `seed-1109` Bxe4,
`anchor-807474-26` Qxd1. Still leaving: `seed-773` Bxc3 (f6 joins), `seed-997` Rxc1+ (by T as well),
`anchor-2206152-40` Qe8, `anchor-1103236-24-lead1` g5 (verdict none), and Nxf6+ of example 13.

The registry with both against the rules before: 19 keys change (19 moves leave, 2 join), one question
from threat to none (threat 916, unclear 146, none 678). Named keys 6 of 7, R5 16 of 24, verdicts 28 of
43. `classify_threat` now runs in a thread in the overlay and in `grade_question`, since C is a
material search per win it looks at. Checked in the running app: no arrow at example 13, dxe4 and Nxe4
at example 15, nothing at example 14.

### Open for the owner

1. The two rules of D-72 are in without a spot-check; new positions in the inbox take its place.
2. Still open from round 2: a mate next to a material win, the copy, and the spot-check of round 1's
   43 keys.

## Round 4 (2026-12-11): examples 16 to 19

Four positions of one game (3252409). Two are false threats with a narrow cause (16, 19), two hold up
under Stockfish (17, 18). Spot-check sheets for the two candidates:
`reports/threat-check/rule-candidates-2026-12-11-round4.md`.

**Two candidates, switches on `GraderRules`, off in the registry until the owner decides** (four after the owner's labels, see below). Measured
against the registry (D-72) on the recordings, `scripts/threat_check/measure_rules.py`:

| # | rule | switch | example it fixes (3 live runs) | recorded questions changed (of 1,740) | labels |
|---|---|---|---|---|---|
| P | an engine line that plays a parry on the opponent's next move, and costs less than a parry played at once, is a parry | `parry_a_move_later` | 16: Bc7 leaves, verdict none, 3 of 3 | 5: four from unclear to none (`seed-419`, `seed-804`, `seed-987`, `anchor-820226-25-lead1`), one key loses a move (`seed-1281`: Nxe4, Bxb8 stays) | R5 16 of 24, named keys 6 of 7, verdicts 28 of 43, anchors 85: all as before |
| T2 | a first capture that pays nothing on its square reads what it takes afterwards off the search's line | `trade_reads_line` | 19: gxh5 leaves, Bxb2+ and Qxf2 stay, 3 of 3 | 11 keys (10 moves leave, 2 join) as first measured; 10 keys with the legal-recapture test added after the labels, see below | all as before |

Both together: 12 keys change (11 moves leave, 2 join), threat 916, unclear 142, none 682. Examples 17
and 18 keep their arrow under both.

**P was measured in three shapes** and only the third is kept in the code. The cost alone (an engine
line below the costliest parry is a parry) changed 16 questions and turned on engine noise where a
second idea costs about what the parry does (`seed-1281`: Bxb8 0.224 against the parry Nxg7 0.228, both
key moves left). The line alone (the third move is a parry) changed 14 and took out a real fork: at
`anchor-114789-21` the attacked pawn steps away with c4 Qe4 d5, the reply played in the game, at 0.34
ES where no parry costs more than 0.07; the anchors with the game reply in the key fell from 85 to 84.
The two together: 5 questions, none of those two.

**T2's two joins.** At `anchor-1596237-27` Nxb6 and exd6 now point at each other (each a trade in
front of what the other takes) and both stay, as D-67 settles it
(`_redundant_next_to_a_win_that_stays`). At `anchor-2230789-37-lead2` it is a swap, and the weaker
result of the eleven: exf5 leaves as a trade in front of Qxb7's pawn, and d6+, until now a delay of
exf5 (the check in front of it), has nothing left to be the delay of and joins. Key after: Qxb7, d6+.

### The owner's labels on the two sheets (2026-12-11)

13 of 16 `ok`. The three others, each with its cause and a refinement, built as switches as well:

| sheet item | label | cause | refinement |
|---|---|---|---|
| `seed-1281` (P) | "drop Bxb8 # it's a trade, I don't see a material win" | Not P's doing: Bxb8 was in the key before. A knight (3) and a bishop (2) are both en prise. The bishop saves itself by taking a guarded knight (Bxb8 exf5 Bh2). D-65 asks whether the player's best capture is worth less after the move, and the knight is still there, so it saw no parry; the line cost 0.22, what the second capture was worth. | `parry_any_capture`: a parry takes away any capture the player had, not only the best |
| `anchor-971216-16` (T2) | "keep Qxe4+" | T2 called Qxe4+ a trade because the static count prices it at nothing: the knight on c3 "guards" e4 but is pinned by the bishop on b4. It is a pawn with check. | T2 itself: a trade needs a legal recapture on the square (`_is_trade`). No new switch |
| `anchor-2230789-37-lead2` (T2) | "drop d6+" | The swap named above: d6+ was a delay of exf5 only, and a move stays when everything that makes it redundant has left the key itself. | `delay_of_a_delay`: a move that only a delay makes redundant is a delay too |

A first try at the T2 refinement (the search's own line must take back) lost two `ok` labels
(`seed-951`, `anchor-1596237-27`): where taking back loses as much as declining, the search's line
declines. The legal recapture keeps both.

### The owner's labels on the second pass (2026-12-11)

The two refinements changed nine further recorded questions (sheets three and four in the report).
Eight `ok`; `seed-1281` "drop Nxe4", which all four switches together already give (verdict none);
and one miss:

| sheet item | label | cause | refinement |
|---|---|---|---|
| `anchor-120490-50-lead1` (`parry_any_capture`) | "keep Qxd3" | Qxd3 takes a knight (it pays on its square) and from d3 guards the knight on d1 the player could take. The widened parry test read "a capture of the player's is worth less" and made it quiet. | In `_is_parry`: a capture that pays on its own square is left to D-65's first reading (the best capture). Taking a loose piece is the threat itself (D-70). No new switch |

**All four switches together** (`ROUND_4` in `measure_rules.py`) against the registry (D-72), after
both rounds of labels:

| reading | registry | round 4 |
|---|---|---|
| the 25 labelled sheet items, key and verdict equal to the label | 2 | 25 |
| examples 16 and 19, the owner's key (3 live runs each) | 0 of 6 | 6 of 6 |
| examples 17 and 18 keep their arrow (3 live runs each) | 6 of 6 | 6 of 6 |
| recorded questions: threat / unclear / none (of 1,740) | 916 / 146 / 678 | 913 / 139 / 688 |
| questions whose key changes | | 16 (17 moves leave, 1 joins) |
| anchors whose game reply is in the key (of 363) | 85 | 85 |
| R5 keys (of 24), named keys (of 7), first-sheet verdicts (of 43) | 16, 6, 28 | 16, 6, 28 |

Each alone: P 1 key and four questions from unclear to none; T2 10 keys (9 moves leave, 2 join);
`parry_any_capture` 5 keys (6 moves leave), two questions from threat to none and three from unclear
to none; `delay_of_a_delay` 1 key. The four switches together change 23 recorded questions (16 keys,
7 more from unclear to none), and every one carries an owner label that the result equals. The two
other labelled items no longer change: `anchor-971216-16` (Qxe4+ stays) and `anchor-120490-50-lead1`
(Qxd3 stays), both as labelled.

Seen on the way, not touched: the static exchange (`capture_gain`) counts a pinned defender, so Qxe4+
at `anchor-971216-16` is no paying capture under D-70 (`pays=0`). It is in the key by the material
search, so nothing is drawn wrong there; a capture the search does not confirm would be missed.

### Open for the owner

1. Still open from the earlier rounds: a mate next to a material win, the copy, the spot-check of
   round 1's 43 keys.

Settled 2026-12-11: examples 17 (Nxe4) and 18 (Nd6) stay threats, no rule change.

**In the registry since 2026-12-11 (D-73 in CONTEXT.md):** all four switches (`parry_a_move_later`,
`trade_reads_line`, `parry_any_capture`, `delay_of_a_delay`), owner: "yes, flip them on". "Registry
(D-72)" in the tables above is the rules before D-73 from here on (`BEFORE_D73` in `calibrate.py`).
Checked in the running app on game 3252409: nothing drawn at ply 18, Nxe4 at ply 28, Nd6 at ply 30,
Bxb2+ and Qxf2 at ply 37. Seven positions of this round are in the grader fixture
(`overlay-16` to `overlay-19` and three sheet items), `seed-1281` there carries its new key.
