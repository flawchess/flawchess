# Phase 288: Sparring

Seed: `SEED-261204-eji` (D1 to D10 are settled there and not repeated in full here). Promoted by the owner on
2026-12-24 as one phase, with schedule, streak and leaderboards. Built autonomously overnight; the owner
iterates on the result.

**Limits for this phase (owner):** no merge of the phase branch, no push, no deploy, no writes to prod, no reset
of the dev DB. Existing Train modes and regular bot games keep working as they are, apart from the
resignation switch (`e2b6734bc` on `main`).

## Goal

A fourth Train mode: a normal game against a bot in which the player is asked for the bot's threat, sometimes
for "one critical move or several?", and confirms every move. The server grades the answers while the game goes
on.

## Decisions

### From the seed (short form)

| # | Decision |
|---|---|
| D1 | The mode is called Sparring |
| D2 | The server grades. Grading starts when the bot has chosen its move, before it is shown. The game clock pauses when the player answers before the grade is there; after 3 s the question is unscored and the game goes on. An unreachable server never blocks the game. Live games get reserved engine capacity |
| D3 | Threat question on every move after the opening, also outside the drill's eval band; not in check; ends when the game is decided |
| D4 | "One critical move or several?" at critical positions plus decoys; the answer is revealed after the move. 1 point for the guess, 2 / 1 / 0 for the move. Removable |
| D5 | Move preview, then confirm or take back. Safe 1, blunder 0. With live feedback on, the move after a wrong threat answer does not score (reversed by D-76: it scores) |
| D6 | No drill timers; 10+0 and slower |
| D7 | Daily goal 0 to 3 games, default 1, also the most games a day. A game resigned before move 10 uses a slot and does not count to the goal (amended by D-51) |
| D8 | Weekly Points and Score %. A game counts when the bot's rating is at most 250 below the player's (200 until D-91); players without imported games are left out; Score % only with all three checks on |
| D9 | Review on the analysis board, with the stored threats drawn, for every player |
| D10 | Eval past 8 (5 since D-88) for either side on two player moves in a row banks the points, no reopening. At most 40 scored moves (50 since D-58). Repeated positions never score |

### Taken for the owner (Claude, overridable)

The seed's own defaults apply (decoys 25%; unclear keys accept both answers for 1 point; blunder = the project's
threshold on expected score; a complete day stays complete). Further ones:

- **D-11 The routine starts at move 9** (ply 16, Threat Check's `MIN_QUESTION_PLY`), for all three checks. Before
  it the game plays like a regular bot game, without the confirmation. Reason: book moves would be free "safe"
  points. **Amended by D-56:** move 6.
- **D-12 Turns without a routine:** a position that occurred before in the game, and a position with one legal move. Nothing is asked, confirmed or scored. In check only the threat question is left out.
- **D-13 A smaller threat is not a wrong answer** (1 of 3 points, as in the drill), so the move after it scores.
  The guess of D4 also scores after a wrong threat answer: D5 speaks of the move. **Amended by D-76:** the move scores after a wrong answer too.
- **D-14 Decided is read at the player's turns.** The first turn past 8 still scores, the second one banks and
  does not. A turn without a grade (server away) neither counts nor breaks the row.
- **D-15 Points belong to the week the turn was scored in,** and count at once. A game that is left unfinished
  keeps what it has earned and lost, so that leaving a bad game does not save the Score %.
- **D-16 Reserved capacity only while somebody plays:** the last two workers of the pool are kept free of
  background searches for a few minutes after each live request (one on a pool of two or three, none on a pool of
  one). Otherwise a third of the server's eval capacity would stand idle all day for a handful of games.
- **D-17 The end of a game reaches the server through the existing store request** (`POST /bots/games`, with its
  offline queue), matched by the game's uuid. No second request that could get lost.
- **D-18 A game in progress is kept on the device** like a regular bot game, under its own key, so both can be
  open side by side. Starting a new Sparring game ends an unfinished one; its slot stays used.
- **D-19 Day and streak:** a game belongs to the local day on which it started. Any one finished mode completes
  the day (282 D-30).
- **D-20 Coach:** Sly the Coyote, who has announced the mode on the teaser card. Rules stepper as in the other
  modes. **Amended by D-57:** rules and setup only. **Amended by D-68:** Onyx the Cat.
- **D-21 The player's rating for D8** is the stored rating anchor (lichess scale): the one of the game's time control
  if there is one, else the one with the most games. Fixed at the start of the game. **Amended by D-53:** the same rating for
  every time control.
- **D-22 "Disagree" reports** stay with Threat Check; Sparring has none yet.
- **D-23 Score % qualifies from 3 games a week** (Threat Check asks for 18 sequences or three default sessions, so
  both need about three days). Refined by D-47.
- **D-24 The material search stops at 80,000 nodes in a live game** (300,000 in the drill), because it is pure
  Python and somebody waits. 5% of 945 positions hit it; they count as unclear, so "No threat" and an arrow on
  a threat the engine confirms are both accepted for 1 point. (Corrected after the review: an arrow that neither the
  graded lines nor its own search support is still called a false alarm.) **Amended by D-62:** only where the search found no threat.
- **D-25 The veto runs at 600,000 nodes in a live game** (1.5M in the drill). A key within about 0.02 expected
  score of the bar can differ from the drill's.
- **D-26 D8 compares with what the bot plays, not with its label:** label plus `BOARD_BOT_RATING_CORRECTION`
  (+100 from 875, +300 from 1475, +500 from 1700; the low end of the estimates in
  `reports/bots/bot-strength-2026-12-24.md`). Set it to zero when the bots are relabelled. **Superseded the same day** by
  the new labels, merged into this branch: the label is the strength, the correction is gone. D-44's copy is exact now.
- **D-27 With live feedback off nobody waits for a grade,** so the 3 s limit does not apply and an answer graded
  late still counts. The limit protects the player from waiting, not the score.
- **D-28 With live feedback on, the missed threat is not named during the game** (seed: "right or wrong, without
  showing the missed threat"), neither on screen nor in the response. The review shows it.
- **D-29 A reload may replace the bot's last move** while the player has not acted on that turn: the bot's move is
  chosen on the device and may not have been saved there yet. The turn is graded again. Any other difference
  between the client's moves and the server's is refused, and the game goes on without the server.
- **D-30 A mode switched off (goal 0) starts no Sparring game.** The setup says so and points to Turn on, on the
  mode's card in Train.
- **D-31 Named bots only,** no custom bots: their strength is not measured, so their games could not be ranked.
- **D-32 Confirmation belongs to the blunder check:** with that check off, before move 6 and after banking, a move
  is played at once, as in a normal bot game. A move under confirmation can be taken back as often as wanted.
- **D-33 The coach takes the bubble slot.** The bot is silent during the game, except for a draw offer (shown only
  when no question is open) and its parting line in the result dialog. **Amended by D-57:** the bot is the coach; its usual
  chat lines stay out.
- **D-34 Copy and sounds:** a wrong threat answer says "look again" and names nothing (D-28). Buttons: "No
  threat", "One critical" / "Several", "Take back" / "Play it". Sounds as in Threat Check; a safe move is its
  coin only.
- **D-35 Scrolling back** takes back a previewed move and shows "Back to the game"; the clock runs on.
- **D-36 A reload while a verdict was awaited** asks the question again, unless the server already has the answer.
- **D-37 Promotions are queens,** as in the other Train boards and the bot game.
- **D-38 Discarding an unfinished game keeps its slot of the day used,** otherwise a bad game could be thrown away.
- **D-39 One launch notice at a time, the newest first.** It hides the older ones, with their "New" pill and glow,
  until it is dismissed. Three notices above the cards would push Start off a phone screen.
- **D-40 No level setting:** the bot is the difficulty.
- **D-41 The card says Resume only for a game in progress on this device** (the board lives in the browser). A done
  day whose goal was raised still offers Start; otherwise "No games left today". The nav badge does not count a
  game in progress whose slot is used.
- **D-42 "Next Sparring game" leads back to the setup,** not straight into a rematch.
- **D-43 Feature route:** a last step `sparring`, as Threat Check had one.
- **D-44 The 200-point rule is explained by the label** ("at most 200 points below your own rating"; 250 since D-91). By D-26 a bot
  labelled somewhat lower counts too, so the copy is stricter than the rule, never looser.
- **D-45 Stored threat arrows on the analysis board need no setting** and show for every player, on the moves of
  the game only. An admin who switched the live threat arrows on sees those instead.
- **D-46 Moves that have not reached the server when the game is stored score nothing.** The game itself counts to the
  day. The result dialog says so. Keeping them would need a second queue next to the one for finished games.
- **D-47 A game counts in full for the Score % ranking from 20 possible points;** shorter ones add up. Whole games gave
  22 to 87 in the app. Without it, three games left after one right answer each ranked first with 100% (review). The Score % board
  shows this number of full games, so it can be lower than the one on the Points board.
- **D-48 A Sparring game is saved from its start and when it is left inside the app.** A regular bot game is saved only by
  a move or a hidden tab, so leaving it inside the app gives the thinking time back; that stays as it is.
- **D-49 A game that ends after midnight follows the late-completion rule of the other modes:** it completes the day it
  started on, but if Train was opened after midnight, the missed day may already have cost a freeze or the streak. A game
  of 20 to 60 minutes meets this more often than a drill of five. **Kept by the owner, 2026-12-24.**
- **D-50 The puzzles' engine is stopped during a Sparring game** and starts again after it: an iPhone page has room for about
  three wasm memories, and the game brings its own.
- **D-51 A raised goal gives the slot of an early resignation back** (owner, 2026-12-24; amends D7). Otherwise the raised
  goal could not be reached. The goal has to be higher than the one the game was started under (`goal_at_start`), so moving
  the slider down and up again hands out no games. A game that was left or discarded keeps its slot used (D-38).
- **D-52 A hidden tab stops the clock,** as in regular bot games (owner, 2026-12-24).
- **D-53 The setup shows the player's estimated rating and mutes the bots that do not count** (owner's UAT, 2026-12-24); they can
  still be played. It is the rating the server compares with (`sparring_rating` of the profile), not `current_strength`, which is on
  the blitz scale and more recent; the player's row in the game shows the same one. To have one number before a time control is
  chosen, D-21 no longer looks at the time control: the rapid rating, else the one with the most games. Only 30+20 was ever
  different, for the 12 of 755 rated players on prod with a classical rating. Without a rating no bot is muted, and the coach
  says that no game counts. **Not a Lichess blitz equivalent** (asked by the owner the same day): the labels are not blitz ratings.
  Checked on the stored rapid games, they fit the players' rapid ratings (+26) and are 154 points off their blitz equivalents;
  see "Blitz or rapid?" in `reports/bots/bot-strength-2026-12-24.md`. **A player without a rapid rating gets a rapid equivalent**
  (owner, same day; 104 of 755 on prod): the rating with the most games, converted by the ChessGoals table. For the 281 players
  with 100 games of both, blitz is 175 points below rapid at the median, converted 0 (median error 63). A rating outside the table is used
  as it is (1 player).
- **D-54 The top row ("2400+") counts for every rated player** (owner, 2026-12-24). Its label is a lower limit, and nobody can pick a
  stronger bot. Before, no bot counted for a player above 2600 (5 of 755 on prod). A player without a rating stays off the boards (D8).
- **D-55 Maia reads the threat questions at the player's Lichess blitz equivalent,** as in the drill. Not a new rule, a bug fix: the
  rapid rating went in as it was, about 200 points too high, so threats counted as fair to ask that the drill leaves out.
- **D-56 The routine starts at move 6** (ply 10; owner's UAT, 2026-12-24; amends D-11), for all three checks. Threat Check itself keeps
  move 9. Checked on 120 stored dev positions each from moves 6 to 8 and 9 to 11: grading takes as long (median 0.6 s, p95 about 1.4 s), 16% of the turns
  hold a threat (29% at moves 9 to 11), 7% are unclear in both, 7% have one critical move (10%). The threats are sound: hanging pieces, pawns
  that hit a piece, early queen raids. So the three extra turns mostly ask for "No threat" and a safe move, 2 easy points each. The cap of 40 scored
  moves would now cut about 9% of the bot games of 20 moves or more on prod (6% with the start at move 9), hence D-58.
- **D-57 The chosen bot asks the questions, not Sly** (owner's UAT, 2026-12-24; amends D-20, D-33). It speaks of its own threat: "What's my
  biggest threat?", "You spotted my threat.", "Not my threat. Look again.", "I offer a draw.". Sly still presents the mode: rules and setup.
- **D-58 At most 50 scored moves a game** (owner, 2026-12-24; amends D10, was 40). About 3% of the bot games of 20 moves or more on prod are longer.
- **D-59 The setup dialog warns about a bot that is too weak** (owner's UAT, 2026-12-24; adds to D-53): the app's warning box under the bot's name,
  "Too weak for the leaderboards.", in place of the grey hint beside the checks. Without a rating the hint stays, as it is the same for every bot.
- **D-60 The host stays on top while the bot list scrolls** (owner's UAT, 2026-12-24), in Sparring's setup and on the regular Bots page: avatar and
  bubble together, since the avatar alone would lie over the cards. Hilda's feedback ask on the Bots page scrolls away as before.
  Since the rebase onto Phase 289 the names of the playing styles are part of the same sticky block (two of them would slide over each other).
- **D-61 A move instead of an answer shakes the question box** (owner's UAT, 2026-12-24), with the drills' animation and golden border, at the threat and
  the critical question. Only a legal move of the player's own does it; a move of the bot's piece is still the answer to the threat question.
- **D-62 A threat found by a capped search is a threat** (owner's UAT, 2026-12-24; amends D-24). "Unclear" came up with a rook on the queen, since the
  cap is hit where a lot hangs, so on the plainest threats. Measured on 50 capped positions (35 of 600 from stored games, and the 15 Sparring turns in
  the dev DB) against the finished search: where the capped one found a threat (41), the finished one does too, 36 times with the same key. Where it found none (9), it missed one twice, so those stay
  unclear. The key moves it misses (4) are material wins among the engine's lines: after a capped search such a win counts as a smaller threat (1 of
  3 points, not wrong). Also: next to a threat that is too hard to ask for, an arrow on another line that costs the threat bar is accepted.
- **D-63 A threat that is too hard to ask for is called hidden, not "unclear"** (owner's UAT, 2026-12-25). After 11...Nb4 and 12...Be7 the bot did
  threaten ...Rb8, trapping the queen (expected score 0.62 to 0.20, and to 0.32). The grader found it; the drill's rule for keys by the engine test
  alone (285 D-02) made it "unclear", since the queen falls after the material search's 4 plies. **The scoring stays:** no way found to tell the
  fair ones apart. On prod (64 drill answers on such keys) 3 of 15 were caught where the engine's line wins 2 points of material or more, 6 of
  49 on the others, and 285 found few caught even where Maia plays the move often. New is only what the bot says, for `engine_only` and `maia_cut`: "I have
  a well-hidden threat." after "No threat", "You spotted my hidden threat." for the right arrow. "Unclear, so accepted." stays where it is true. The
  hint does not name the threat (D-28), and the move after it still scores. In a sample of 205 turns 2 were `engine_only`, 8 `maia_cut`.
  **Amended by D-66:** a threat with a forced loss is asked for, and only `maia_cut` is still called hidden.
- **D-66 A threat whose loss is forced is asked for, however late it falls** (owner, 2026-12-25; Threat Check rules version 9, on `main`). "If it's hard to
  find but clearly forced, I want to keep it in." An engine-only key gets one more search, of the defender's six best replies: when every one within 0.10
  expected score of the best loses 2 points of material or gets mated, it is a threat like any other (3 points, "No threat" is wrong). It is the drill's
  own check (`prove_forced_losses`), at the live budget of 600k nodes, which agreed with the drill's 1.5M on 120 of 125 questions. What stays `engine_only`
  has no forced loss, so the bot no longer claims a hidden threat there: "Unclear, so accepted." The Maia cut stays (owner).
- **D-64 The guess and the move are two lines** (owner's UAT, 2026-12-25): "Wrong, only one was good." and "Your move was good.", each with its own mark
  and color. "No, one critical. Good move." read as a contradiction. The panel is 124px high on phones (was 120), rows are tighter with two results.
- **D-65 The points stand in the row above the board** (owner's UAT, 2026-12-25), in its middle, since next to the bot's clock they would read as the bot's.
  Before, they were in the player's row below the board. With live feedback off there are none, as before.
- **D-67 A turn also records what was tried and how long it took** (owner's UAT, 2026-12-25: the record is what Sparring is improved from).
  Before, a turn held the position's grade, the question, the answer, the guess, the move with its cost, and the points. New, for the record only,
  nothing of it is scored: the moves taken back under confirmation (`taken_back`, the first 20), the time on the player's clock at the answer,
  the guess and the move (`answer_ms`, `guess_ms`, `move_ms`; the wait for a verdict and a hidden tab are not in it), and the Threat Check rules
  version of the grade. They go out with the move, so a last turn without a move (resigned, out of time) has none of them. Not stored: the
  engine's lines and Maia's policy behind a grade, which can be computed again from the game.
- **D-68 Onyx the Cat presents the mode, not Sly the Coyote** (owner, 2026-12-25; amends D-20, D-57): the card, the rules and the setup.
  In the game the chosen bot still asks, so the card's pitch now says "we ask you the questions", not "I". The other copy stays.
- **D-69 "Unclear" says why when no single move is the threat** (owner's UAT, 2026-12-26). After 1.e4 c6 2.d4 d5 3.Nc3 dxe4 4.Nxe4 Bf5 5.Ng5 Nf6
  6.N1f3 a pass costs 0.16 to 0.22 expected score against Ne5, Bc4 or Bd3, and none stands out by 0.15 over the fourth line. The grade stays; the
  bot now says "No clear threat, only plans." The feedback has `no_clear_threat` for it, set only for the grader's own "unclear". A capped
  search and an engine-only key keep "Unclear, so accepted."
- **D-70 The game review shows where points were scored and lost** (owner's UAT and explore session, 2026-12-26; built the same day). After a
  game the analysis board only had the red threat arrows: not the player's answer, not whether it was right, no points. In the 33 finished games on dev
  108 of 346 turns lost points, about 80% of those points at the threat question, and in 91 of the 108 the move cost less than a mistake, so the
  usual badges never point there. Everything needed is stored in `sparring_turns`: no migration, and past games get it too. The drills' solution pages
  are not reused: they are built around a drill sequence, and the analysis board does the review (seed).
- **D-71 One points chip per scored turn, on the player's move in the move list,** "scored/possible" of the turn, e.g. `2/4`. Grey for 0, yellow for
  partial, green for full, by the share, so 1 of 1 is green (owner). Right-aligned in the move's column (owner). When the game ended between the answer and the move, the chip is on the bot's last move (overridable). Set aside: a chip each on the bot's and the player's move (twice the clutter),
  and one on the bot's move (reads as the bot's score, and sits a row too high when the player is White). No chip on a turn without scored parts
  (graded too late, after banking). Only the player sees the chips, as with the threat arrows.
- **D-72 A click or tap on the chip opens the position before the player's move,** where the questions were asked and where the threat arrows apply. The
  chip gets a selected ring, since the board then marks the bot's move. Hovering changes the strip only, not the board. Changed 2026-12-29 (owner's
  UAT): the strip shows the turn's breakdown whenever that position is on the board, also when stepping through the game, without a click, since the bot's
  last move matters less there. Two things go first: a bot's mistake or blunder, for its Best and Punish, and the stepper of an opened line. There a click on
  the chip shows the breakdown, until the player goes to another move. The player's own move always has the usual strip.
- **D-73 The move info strip breaks the turn down:** at most three parts, each with its own "+N" chip in the
  colours of D-71: the threat (up to +3), the guess (up to +1), and the move (up to +3). The move part adds the points after the critical question and the
  safe-move point, since both judge the same move. Neutral wording, not the bot's voice: "Threat missed +0", "No threat, right +1", "Safe move +1".
  Only scored parts show. On a phone the "Analyzing" badge stays at the end of the breakdown (owner, 2026-12-26). The guess names the player's answer in the words of the buttons, "Guessed one critical" or "Guessed several", and the chip says whether it was right (owner, 2026-12-26: "One good, wrong" could be the truth or the answer).
  The parts stand in the order they were asked, and the player's move ("10. Nf3") right before its own verdict, or bare at the end when it was
  not scored. Changed the same day (owner): with the move first, "18... Bxf7 Not the threat +0" read as a verdict on Bxf7. That label
  is now "Wrong threat": "Not the threat" can also mean that there was none, and "Wrong arrow" leaves open which of the arrows on the board (owner).
- **D-74 The player's own arrow shows on that position too** when it was wrong, in the drill's neutral colour. A caught threat is the red arrow itself;
  smaller threats stay thin. On a graded turn the stored threats also replace an admin's live threat arrows: the answer was graded by them. The arrows show whenever that position is on the board, not only after a click on the chip.
- **D-75 "Review game" opens at the first turn that lost points,** with its breakdown in the strip. Without one it opens as before, at the first turn that
  can have questions.
- **D-76 The move scores after a wrong threat answer too** (owner's UAT, 2026-12-26), with live feedback on or off. Reverses D5. "Look again" is a hint,
  but some help is fine in a training game, and the wrong answer has already cost its points. In the review the move's missing points looked like
  an error ("18... Bxf7", the best move, without a chip). Scoring no longer depends on the live feedback. Points stored for dev games before this change
  stay as they were on the weekly boards; the review and the summary work them out anew.
- **D-77 A spotted hidden threat earns 3 of 3** (owner, 2026-12-26), like a plain one; it earned 1 of 1 (D-63), so the hardest finds paid the least.
  Every other answer there stays 1 of 1, so missing a hidden threat costs no Score %.
- **D-78 The statistics of the result dialog are also on the analysis board,** in a Sparring card on top of the Stats tab (owner, 2026-12-26): points
  with Score %, and the line per check. Both places use the same components and the same server code; the score comes with the review
  request, so there is no second one. Left out: the dialog's notes on the daily goal and the leaderboards, which are about the day the game was played
  (overridable). The Stats tab shows for a Sparring game even without an engine analysis, since these numbers need none.
- **D-79 The score looks as in the other Train modes** (owner, 2026-12-26), in the dialog and on the card: the Score % ring in green, yellow or red on
  the left with the points below it, the lines per check on the right, at every width. The tile with the game's result is gone; the dialog's title says it. The lines
  are called "Threat check" (was "Threats") and "Blunder check" (was "Safe moves"), also "Critical guess" (was "One critical or several") and "Critical moves" (was "Moves after that question"),
  so that each fits one line on a phone (overridable). They show points and Score %, in the ring's colours. They no longer show
  "3 of 5" right answers: 60% next to a Score % of 42% would contradict it (overridable). Score % is floored, as in the other modes (was rounded).
- **D-80 The setup dialog also warns when a check is off** (owner, 2026-12-27; adds to D-59): "Score % board needs all checks.", in the
  same box under the bot's name. The grey hint "All three count for the Score % board." is gone. A bot that is too weak keeps its own warning, and
  without a rating there is none, as the checks change nothing there.
- **D-81 The card's rules say that the threat question adapts to the rating** (owner, 2026-12-27): a threat that is very hard to spot at the
  player's level costs nothing when missed and earns the full 3 points when found (D-63, D-77). The owner took the full points after a missed
  hidden threat for a scoring error (game 99 on dev, 9...Ne4 with ...Qb4+: Maia gives it 11% at their 1583 blitz, 17% at 2000, 48% at 2400). Only on
  the card, not in the rules stepper, whose points step is already the longest.
- **D-82 Moving counts as "No threat"** (owner, 2026-12-27; amends D-61; **reversed the next day by D-87**). A legal move of the player's own during the threat question answers it with "No threat" and goes
  straight to its preview, where the verdict shows ("I have a threat. Look again."), so an obvious turn takes one step less. The button stays. The question box shakes only at the critical question now.
  - *Why not skip the questions on calm turns* (the owner's first idea): in the owner's 7 dev games, 69 of 142 threat questions came on turns that looked calm (no capture or
    check in the last two plies, no new attack on a loose or bigger piece). 12 of them held a threat, and the owner missed 6 of those 12, against 5 of 35 on the other turns;
    4 of the 7 blunders fell there too. Small sample, rough rule. Skipping by the server's verdict would tell the player that silence means safety. The blunder check stays on every move.
  - Default (Claude, overridable): with the blunder check off the move is played after the verdict, but waits for "Take back" or "Play it" when the bot has just said that it has a
    threat (hidden ones included).
  - Not recorded: whether "No threat" was pressed or came with a move. To compare how often each misses a threat would take a column in `sparring_turns`.
- **D-83 The move stays on the board during the critical question** (**obsolete since D-87**; owner's UAT, 2026-12-27; amends D-82, which put it back for the question: it looked taken back). The question then reads
  "How many good moves were there?". Nothing takes a move off the board but the player.
- **D-84 The first threat question of a game announces itself and needs a real answer** (owner's UAT, 2026-12-27: easy to miss out of the opening; amends D-82). The box shakes with its golden
  border when the question appears and says "My questions start now." (not on short screens, which have no row for it). A move there shakes it again and does not count as "No threat".
- **D-85 A blunder is 0 of 3 in the blunder check** (owner, 2026-12-27; amends D5, was 0 of 1); a safe move stays 1 of 1. It mirrors the threat question, where a miss is 0 of 3 and
  a correct "No threat" 1 of 1. Reason: the owner's game 110 on dev, lost in 11 moves by 9...Nb4 (eval -0.07 to -5.5), still had 68%; it is 62% now.
  - *Only Score % falls.* On the Points board a blunder still just misses 1 point. Minus 2 for a blunder would show there too (59% for that game), but means negative turns in the
    chips and a migration (`ck_sparring_turns_points`); not taken.
  - Average over the 10 finished dev games with a scored blunder: about 4 points of Score % less. Points stored for dev games before this change stay on the weekly boards, as with D-76.
  - The rules' points step says it: "a safe move 1 (a blunder 0 of 3)". Its last sentence is shorter for it, since one more line makes the board smaller in every step on a phone.
- **D-86 A bot's line after its win fits every win** (owner, 2026-12-27). There is one line per bot and result, so "That was a fair, long fight" (Nell) came after those 11 moves. 31 of the
  36 "bot won" lines claimed a long, close or hard game, or a well-fought one, and are new; a test keeps such claims out. Regular bot games have the same lines.
- **D-87 Only an arrow or "No threat" answers the threat question** (owner, 2026-12-28; reverses D-82, D-83 falls with it, D-61 is back). "I constantly forget to draw the
  threat arrow": a move there shakes the box again and is not played. D-84 stays: the first question of a game announces itself.
  - The owner's 12 dev games: before D-82 8 of 47 real threats were answered "No threat" (17%), since then 11 of 26 (42%, three games). They cost 33 of the 52 points lost since, 24 of 60
    before. After 9 of the 11 the move was still good (under 0.05 expected score), so the threat was often dealt with, or missed without harm, but not named. Small sample.
  - *The question stays on every turn:* 73 of about 200 held a threat (37%). *Not left out where the player can simply recapture:* 11 of 20 such turns held a threat, 4 were missed.
- **D-88 A game is decided from 5, not 8** (owner, 2026-12-28; amends D10), still on two of the player's turns in a row. The owner's game 111 on dev was graded +5.3 to +5.7 from move 43
  on, with rook and bishop against a bare king at the end, so 8 was reached only in the final position; 5 banks at move 44. In game 66 (lost) it is move 22 instead of never.
  - In 1,500 analysed rapid games of the owner the side ahead scored 87% from 5 on, 92% from 8 on, 81% from 4 on. 4 is too early: game 111 fell from +4.6 (move 23) to +2.1 (move 40).
  - *No extra rule for a bare king:* king and pawn against king is worth the questions.
  - Games banked before this change stay as they were.
- **D-89 On a quiet turn the move is played at once** (owner, 2026-12-28; amends D5, D-32): the bot has just said "Correct, no threat." and does not ask the critical question. Every other
  turn keeps "Play it", also one with a false alarm, an unclear or hidden threat, a check, or a grade that came too late. The move scores as before, a blunder 0 of 3.
  - Why there: 79 of 200 turns were quiet, with 2 blunders; the other 121 had 9. The confirmation changed the move on 3 of 145 turns, and 7 blunders were confirmed.
  - With live feedback off every move is confirmed: a move played at once would tell that there was no threat.
  - Accepted: a slip of the mouse counts on those turns.
- **D-90 A safe move earns nothing, and a blunder takes back what its turn earned** (owner, 2026-12-28; amends D5, D-47, D-73, D-79, D-85, D-89). "It feels quite easy to score high."
  - The owner's 12 dev games (276 scored turns), worked out by the rules of the day, give 82%. 402 of the 780 points were easy: a safe move (95% of the moves) or a right answer where there was no clear threat
    (94%). Real threats were 73%.
  - A turn with a blunder is 0, of at least 3 possible points. In the parts the blunder is negative ("Threat spotted +3", "Blunder −3"), so they still add up to the turn. Never below 0, and never points of
    an earlier turn. So a blunder costs on the Points board too. With "0 of 3" alone, and no point for a safe move, it would have cost nothing there.
  - *Kept: 1 of 1 for a correct "No threat".* It protects quiet games: per turn the game with the most threats then offers about 1.4 times the points of the quietest, today 1.3; without it 2 times.
  - *Not taken: fewer threat questions.* Leaving out quiet turns tells that there is no threat (D-82, D-87).
  - With the threat check off a safe move still earns 1 of 1 (Claude, overridable): a game with the blunder check alone could not score otherwise.
  - A full game for the Score % ranking counts from 14 possible points, was 20 (D-47; Claude, overridable), since a game offers about 30% fewer.
  - The result's line reads "Blunders", their number and the points they took. No Score % there: it could only be 0.
  - The 12 games come to 76% with it (game 110: 63% to 44%, the quiet game 99 stays at 100%). Points stored for dev games before this change stay on the weekly boards, as with D-76.
  - **The decoys stay at 25%** (owner, 2026-12-28; 10% was the open alternative). With fewer, being asked would give away that the position is critical. In those games 10 of 58 questions were critical (planned: one in three), the owner had 3 of the 10
    right and 42 of the 48 decoys, and "several" every time would have given 83%, more than the owner's 78%.
- **D-91 A bot up to 250 points below the player counts for the leaderboards** (owner, 2026-12-29; amends D8, was 200). The belt on the Sparring card follows the
  same limit, as it takes the rows with a bot that counts.
- **D-92 Fewer decoys, and the move scores at critical positions only** (owner, 2026-12-29; replaces the decoy part of D-90, amends D4). Always answering "several" gave too many
  easy points. That the question then hints at a critical position is fine in a training mode; the player still has to look.
  - *Decoy share 15%, was 25%.* The aim is about 2 decoys for each critical position. The owner's games had 48 decoys and 10 critical positions (4.8 to 1), so 15% gives 2.9 to 1 there; at the seed's 8% of critical
    positions it is about 1.6 to 1. No fixed ratio per game: not worth the logic.
  - *At a decoy the guess scores 1 and the move nothing*, as a safe move on any other turn (D-90); a blunder still takes back what the turn earned. 62 of 67 decoy moves in the dev games had
    the full 2 points. The bot says "Safe move." there, not "good" or "inaccurate", and nothing with the blunder check off.
  - *A full game counts from 11 possible points, was 14* (D-47, belts; Claude, overridable), so that it stays at 6 to 7 scored turns. Simulated from 327 stored dev turns: 63% of the games of 6 scored turns reached
    14 before, 34% would now, and 69% reach 11 (7 turns: 83%, 56%, 88%).
  - Points stored before this change stay as they are, as with D-76 and D-90.
- **D-93 Only a recapture on the same square is left out of the critical question** (owner, 2026-12-29; amends D4). The rule skipped every capture right after a capture. Of 49 critical
  positions in the dev games it skipped 19, 10 of them with a capture on another square: "Qxb7" with the bot's knight left on c3, "Nxg3+" in place of taking back on d3. Those are now asked,
  also the easy ones (a queen left hanging). The same goes for decoys. More critical positions also bring the decoy ratio of D-92 closer to 2 to 1.
- **D-94 A running game without live feedback is not on the leaderboards** (owner, 2026-12-29; amends D-15 for these games). The own row showed at once whether the last answer was right, against AC-5. The
  points count as soon as the game is over or left for another one, and a week that closes counts them in any case.
- **D-95 The setup scrolls to the first row with a bot that counts for the leaderboards** (owner, 2026-12-29): it opens at the top, then scrolls down visibly until that row's belt stands right below the
  coach. Once per visit, after the rules and "Play again" too; scrolling, a tap or a key stops it. Without a rating it stays at the top. The dialog's warning is "Too easy for leaderboards, only for belts."
- **D-96 The amount per day is set on the mode cards themselves, with minus and plus buttons** (owner, 2026-12-29): on all four cards, in place of the slider in the
  collapsed "Settings", which is now "Info" ("Level & info" for players without rated games, whose level picker stays in there). Since 2026-12-18 only 60 of 520 Train visitors had opened
  it, and 32 of those changed an amount. Buttons, not a slider: a slider on the card blocks scrolling on a phone and changes when touched. A burst of taps is one save (the wait is 1 s now,
  was 600 ms), and Start saves an unsaved amount before it starts.
- **D-97 No critical question when the second move is an inaccuracy** (owner, 2026-12-29; amends D4, D-92). In the owner's game Nc3 was 0.092 expected score ahead of Ke2, just under the 0.10 of a
  critical position, and the bot said "several were good" although Ke2 is an inaccuracy by the move tiers. "Several" now means that the second move is good too (gap below 0.05), "one critical" stays
  at 0.10, and in between the question is not asked.
  - *Near one bar the truth depends on the search:* that position has a gap of 0.088 to 0.119 in six searches from 200k to 30M nodes. Of the 139 stored dev turns with a gap of 0.03 to 0.16, searched again
    with 3M nodes, none went from below 0.05 to 0.10 or more, or the other way; 5 of the 18 between 0.07 and 0.10 came out critical. A lower bar or a deeper search would only move the doubtful cases.
  - *It costs few decoys:* 8 of the 81 asked so far, so 2.4 instead of 2.7 for each critical position. The share of 15% now applies to the positions with several good moves only.
  - Stored turns and points stay as they are. Personalized Puzzles does not have this problem: it serves no blunder with a gap from 0.05 up to 0.15 (`dead_band_admissible`), and a herring only with
    a second move below 0.05. Sparring keeps 0.10 as the upper end: 20 of its 56 critical dev turns lie between 0.10 and 0.15.
- **D-98 Each drill card has a band with a picture where the Sparring card wears its belt** (owner, 2026-12-29), to tell the four cards apart: a strip of jigsaw pieces with one falling out, an evaluation
  dropping at a "??", and a white rook attacking a black queen (simple pieces drawn for 24px, owner). `ModeBand.tsx`. Compared in the app with patterns over the whole card (tatami, puzzle pieces: they
  run behind the text), a large motif in the header (behind the title on a phone) and icons in the Start buttons (too small to tell the cards apart). The belt is earned and the bands are only decoration, so
  they carry no text and are faded to near gray (owner: in full color they took attention from Start and the size buttons). Cost: 48px a card on a phone.
- **D-99 A decided game is banked only from 15 scored turns on** (owner, 2026-12-29; amends D10, D-88). A quick win offered fewer points, and with fewer than 6 to 7 scored turns too few for a belt.
  The last two graded turns must still be past 5 then, so a game that swings back goes on. It holds for lost positions too: spotting threats matters there as well, and the player can resign.
  - Worked out from the stored evals of regular rapid and classical bot games on prod, the 152 wins against bots at most 250 weaker: 16 (11%) had fewer than 7 scored turns, none would with 10 or
    more. A minimum of 10 brings more questions in 16% of these wins, 15 in 32%, 20 in 47%. Approximate: turns without a routine (D-12) are not left out.
  - Dragging out a won game still does not pay: the extra questions end at 15.
  - The owner's first prod game was the occasion, but it is not changed by it: 22 scored turns before it was banked.
  - Games banked before this change stay as they were.
- **D-100 10+5 is the default time control** (owner, 2026-12-30; amends D6, 10+0 stays on offer). First 16 hours on prod, 15 games of 12 players without the owner: at move 25 of a 10+0
  game the median clock was 3:32 in Sparring (5 games) and 7:05 in regular bot games (61). 6 of the 7 finished 10-minute games past move 25 ended below 1:40, and half of the players chose something
  slower than 10+0 themselves. A saved setup keeps its time control, and the bots page keeps 10+0.
- **D-101 15+10 is the default time control** (owner, 2027-01-02; amends D-100). Prod up to that day, 99 finished games: 8 of 46 at 10+5 were lost on time (5 players, 8 of the 18 losses there),
  2 of 23 at 10+0, none of 22 at 15+10 and none of 8 at 30+20. Regular bot games at 10+5 end that way in 2.4%. In 9 of the 10 timeouts the clock ran down steadily. Small numbers, and the players
  at 15+10 chose it themselves. A saved setup keeps its time control, so this reaches new players.

## Deferred

- The threat's follow-up line in the review (owner, 2026-12-26: not for now, the arrow is enough). The live grader computes it and does not store it, so games
  played until then would not have it.
- The TypeScript port of the grader (fallback of D2, and SEED-261208-r4k stage 2).
- New bot labels: this phase only writes a recommendation. Done the same day and merged into this branch.
- Sparring charts on the admin Activity page (the tenure counts include finished Sparring games).

## Acceptance criteria

"Test" is an automated test, "app" a check in the running app with its evidence in `SUMMARY.md`.

| # | Outcome | Checked by |
|---|---|---|
| AC-1 | Dev measurement of the grading time, one game and eight at once, with background eval load: at least 95% of the answers given 2 s after the bot's move appears have their grade within 3 s | script, numbers in SUMMARY |
| AC-2 | While a live game runs, background searches leave the reserved workers free; without one they use the whole pool | test |
| AC-3 | Migration applies to and rolls back from a database with old rows; `alembic check` is clean | test |
| AC-4 | Scoring follows D4, D5, D-13, D-76, D-77 and D-90 for every combination of answers; unscored parts count neither as points nor as possible points | test |
| AC-5 | The answer key never leaves the server before the player has answered; with live feedback off no verdict or points before the game is over | test |
| AC-6 | A question whose grade takes longer than 3 s is unscored, on the server and on the screen, and the game goes on | test, app |
| AC-7 | With the server unreachable during a game, the game can be played to its end; nothing blocks for longer than 3 s | test, app |
| AC-8 | The game clock pauses while the player waits for a grade, and the clock times in the stored game agree with the clocks shown | test, app |
| AC-9 | Banking after two decided turns in a row (past 5, D-88), from 15 scored turns on (D-99), and after 50 scored moves (D-58); no more questions and points after it, the coach says so; repeated positions never score | test, app |
| AC-10 | Daily goal: the slider limits the games of a day, can be raised during the day, the goal completes the day for the streak, a game resigned before move 10 uses a slot only, a complete day stays complete | test |
| AC-11 | Weekly Points and Score % boards with medals; the rating rule, players without imported games and switched-off checks as in D8 | test |
| AC-12 | Each check can be switched off, and then nothing of it is asked or scored | test, app |
| AC-13 | A reload during the game brings back position, clocks, settings, points and the routine's state | test, app |
| AC-14 | Move confirmation: preview, take back without cost, confirm; the clock runs on | test, app |
| AC-15 | Result dialog: chess result as the title, the Score % ring with the points below it and a line per check with its Score % (D-79), for blunders their number and the points they took (D-90) | test, app |
| AC-16 | The analysis board draws the stored threats of a Sparring game for a player who is not an admin, and no arrows in variations | test, app |
| AC-17 | The Train page has the Sparring card in place of the teaser: goal slider, rules by the coach, state of the day, launch notice, hand-off from the other modes | test, app |
| AC-18 | Desktop and phone: every screen fits at 1280x800, 375x647, 375x553, 933x617 and 816x528, no horizontal overflow, nothing under the bottom bar | app |
| AC-19 | Regular bot games and the three other modes behave as before | test, app |
| AC-20 | Guests can play; their rows go with the guest account | test |
| AC-21 | Feature events go through `trackFeature` | test |
| AC-22 | Bot strength: an analysis of the stored games against humans, used for D8, and a written recommendation; no label changed | report |
| AC-23 | Independent review done, findings fixed or listed; pre-merge gate green | log |
| AC-24 | A finished Sparring game shows one chip per scored turn with the turn's points, coloured by share, and none on unscored turns; no chips for other viewers or in regular bot games; nothing is sent while the game is open (D-71) | test, app |
| AC-25 | A click on a chip opens the position before the move with the turn's breakdown in the strip; stepping to that position shows it too, except after a bot's mistake or blunder (Best and Punish) or in an opened line; the player's own move has the usual strip; hovering leaves the board alone (D-72, D-73) | test, app |
| AC-26 | The parts in the strip add up to the chip, for every combination of scored parts (D-73) | test |
| AC-27 | A wrong arrow of the player is drawn in the neutral colour next to the red threat, a caught threat only once (D-74) | test, app |
| AC-28 | "Review game" opens at the first turn that lost points, else as before (D-75) | test, app |
| AC-29 | Move, severity badge and chip fit side by side, and the breakdown fits two lines, at 375x647 and in the two-column layout (a third line only on foldables in landscape, for some turns with all three parts, and on a phone when a long threat label, "Unclear, accepted" or "Hidden threat spotted", in Frozen Lake also "No threat, right", meets the guess) | app |
| AC-30 | The Stats tab of a finished Sparring game starts with the numbers of the result dialog, also when the game was never analyzed; no card for other games or viewers (D-78) | test, app |
| AC-31 | A move during the threat question is not an answer: it is not played, and the box shakes on every try (D-87, was D-82) | test, app |
| AC-32 | The first threat question of a game shakes the box when it appears, and a move does not answer it (D-84) | test, app |
| AC-33 | After a correct "No threat" without a critical question the move is played at once and scored; on every other turn, and with live feedback off, it waits for "Play it" (D-89) | test, app |
