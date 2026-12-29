# Phase 288 review findings (2026-12-24)

Two independent reviewers with a fresh context: backend (scoring, migration, concurrency) and frontend (clock, routine,
regular bot games, Train page). State: `open`, `fixed`, `accepted` (left as it is, reason given), `owner` (a decision for the
owner).

## Frontend

| # | Finding | State |
|---|---|---|
| F1 | A game left before its first move (or during the engine download) is lost, and its slot is used | fixed (D-48); app: left during the download and before move 1, resumed both times |
| F2 | A game finished offline as the day's last one is never sent from Train: the card has no button | fixed; app: ended offline on the last slot, counted when the connection was back |
| F3 | A late `/move` answer after the end writes the routine half again: a finished game shows "Resume" | fixed |
| F4 | A lost start response uses up the slot: the second tap sends a new uuid | fixed |
| F5 | Closing the result dialog early leaves the Today card stale and the queue entry behind | fixed |
| F6 | Leaving inside the app gives the thinking time back (regular bot games too) | fixed for Sparring (D-48); app: 13 s of thinking still gone after coming back |
| F7 | A late `/turn` answer sets the shown points back | fixed |
| F8 | Drawing a capture with two taps leaves the own piece on the target square selected | fixed |
| F9 | Expected refusals of a start go to Sentry | fixed |
| F10 | "You are offline" shown for every store error, also 422 | fixed |
| F11 | Moves not delivered by the end of the game lose their points, while the dialog says it "counts" | accepted (D-46), the dialog says so |
| F12 | A running game cannot be resumed from the card once Sparring is switched off | fixed |
| F13 | The puzzle grading engine stays alive during a Sparring game: one more wasm memory on iPhones | fixed (D-50); real iPhone in UAT U-5 |
| F14 | "Review the threats" opened while grades are pending keeps the incomplete list for the session | fixed |
| F15 | Two tabs on one game overwrite each other's save | accepted: as in regular bot games |
| F16 | A hidden tab stops the clock, also in this ranked mode | accepted (D-52, owner's decision) |

## Backend

| # | Finding | State |
|---|---|---|
| B1 | A re-sent older move shortens the stored game; the current turn is then graded on the wrong board | fixed |
| B2 | A real smaller threat counts as wrong when the main threat was too hard to ask for | fixed |
| B2b | Against D-24, a capped material search can still show a wrong verdict | accepted, D-24 corrected; the reason is now stored |
| B3 | The Score % board qualifies on three games with one scored turn each | fixed (D-47) |
| B4 | Board points and summary differ when grades arrive out of order around banking | fixed |
| B5 | A game that holds a broken helper pool can shut down its healthy replacement | fixed |
| B6 | The first game after a restart blocks the event loop for 0.6 s | fixed, also for a grading after a restart mid-game; measured 0.7 s before, 0.12 s after |
| B7 | D-31 (named bots only) is not enforced on the server | fixed |
| B8 | Goal raised after an early resignation: the day can end without a slot left | fixed (D-51, owner's decision) |
| B9 | `gave_up` after a wrong verdict gains points (modified client) | accepted: the server cannot tell it from a slow network |
| B10 | `/move` for an earlier ply accepts a move the stored game does not have | fixed |
| B11 | `bot_rating` taken on trust; an old Library game's uuid can complete the day | accepted: needs a modified client, which could as well run an engine |
| B12 | A game over midnight can lose the streak (existing late-completion rule) | accepted (D-49, owner's decision) |
| B13 | `/turn` has no rate limit; an unknown game reserves two workers | reservation fixed; no rate limit, as for the other Train modes |
| B14 | Migration takes a short SHARE ROW EXCLUSIVE lock on `games` and `users` | accepted: deploy at a quiet hour, as with every new foreign key |
| B15 | A move after the weekly grace adds points to a turn answered before it | accepted: a few points at most |

Every `fixed` row has a test that failed before the fix, except F9 and F14 (one option of a query each, read in the code
only). The test of F13 covers the switch in the drill loop, not the memory of a phone.

## Game review (D-70 to D-75), 2026-12-26

A fresh reviewer read the uncommitted change: no scoring error, no leak, no wrong ply.

| # | Finding | State |
|---|---|---|
| R1 | After a mouse click on a chip, stepping with the arrow keys kept the turn's text in the strip (AC-25) | fixed |
| R2 | Opened while the last answers are being graded, the review stayed incomplete | fixed: `pending`, read again as the summary is |
| R3 | "Review game" could stay disabled for up to 31 s when the score request hangs | fixed: 3 s at most, then it opens at the first turn with questions |
| R4 | On a phone the breakdown hides the "Analyzing" badge until the next step | fixed (owner's decision): the badge ends the breakdown's last line, or takes its own when that is full |
| R5 | A PGN pasted over a Sparring game got its chips and arrows | fixed, read in the code only |
| R6 | A breakdown of three lines under the mouse could make the strip flicker | fixed: two lines at most while hovering, read in the code only |
| R7 | AC-26 was tested on five turns only | fixed: a test over every combination of parts |

The tests of R1 to R3 fail without their fixes.

## Whole branch, 2026-12-29

Two fresh reviewers (backend and frontend) read the branch with Phase 291 at `4af30def6`, with most effort on what had come after the review of 2026-12-24. No
blocker. Every finding was checked again before the fix.

| # | Finding | State |
|---|---|---|
| W1 | Leaving the setup while Start is pending: the slot is used, and the game cannot be resumed | fixed: the answer stores the game on the device |
| W2 | A grade that banks the game while the summary waits: the result shows points that are not stored; a belt judged by another request is missing | fixed |
| W3 | A bot move replaced after a reload (D-29) leaves the game banked by the first one, on the server and on the device | fixed, both |
| W4 | Without live feedback the leaderboard shows during the game whether the last answer was right | fixed (D-94) |
| W5 | A wrong guess at a decoy plays the partial score's sound for 0 points (since D-92) | fixed |
| W6 | Turning the device plays the last gain again, with its coins | fixed |
| W7 | Threat check off, a blunder at a decoy: "Blunder check -1/2 -50%" | fixed: never below 0% |
| W8 | The bots page sends a finished Sparring game before its last move has arrived | fixed |
| W9 | `/move` with "a1a1" is a 500 | fixed: 422 |
| W10 | The result dialog opens for one commit before its hold, after a bot's mate or a win with a check off; the bots page has the same hook | fixed (2026-12-29): the hold is derived in the render that brings the outcome, on both pages |
| W11 | A client that asks for two bot moves in turn can tell a decoy from a critical position | accepted: needs a modified client, as B11 |
| W12 | The answer to a move that comes after the next turn's leaves the points one answer behind | accepted: the next answer corrects it |
| W13 | "0/0 pts" for a game that ended before the first question | accepted: a test expects it |
| W14 | The rules say that a move is played at once after a correct "No threat", which is not so without live feedback | accepted: feedback is on by default |

The tests of W1 to W10 fail without their fixes.

### The fixes, read by a third reviewer (2026-12-29)

| # | Finding | State |
|---|---|---|
| X1 | W5 went too far: with the threat check off a safe move earns a point, and the wrong guess before it played the sound of 0 points | fixed |
| X2 | W1 in part: a player who comes back to the setup before the start is answered sees the setup, not the game; of two such starts the device keeps the first, the server the second | accepted: needs a start that takes seconds, and leaving and coming back meanwhile; the first case resumes on the next visit |
| X3 | W6 in part: turned while the gain is on screen, the score went back for up to 0.7 s, or the coins were silent | fixed: the score is right at once; the coins are silent when the device is turned before they land |
| X4 | A start with a malformed `persona_id` is a 500 | fixed: 422 |
| X5 | W3 on the device also lifted a bank that an earlier turn had set, until the next answer of the server | fixed |
| X6 | No test for the server's side of X5 | added; fails without the guard |

The tests of X1 and X3 to X5 fail without their fixes.

### The last commits, at closing (2026-12-29)

A fresh reviewer read `305d08a28..HEAD` (D-95 to D-98 and the fix of W10): no blocker, D-97 and the scoring hold.

| # | Finding | State |
|---|---|---|
| Y1 | An amount set back while its save is in flight (plus, then minus) counts as unedited: the save's answer brings the other amount back, and Start does not wait | fixed: one save at a time, and a value that differs from the one being sent is an edit |
| Y2 | Hovering another chip with a scored turn on the board is not a "preview", so a breakdown of three lines could make the strip flicker | accepted: three lines occur only on phones and foldables, where nothing hovers. A fix was tried and taken back, it made the strip jump after a click |
| Y3 | A failed Start on a finished Sparring day shows no error | fixed, only while there is a button to press again |
| Y4 | A Start that waited for a save can race the re-read of the session that the save asks for | fixed: the re-read is skipped, and caught up when the start fails |

A second one read those fixes. Besides the two points folded into Y2 and Y3:

| # | Finding | State |
|---|---|---|
| Z1 | Y1 is left open when the server stores the save and only the answer is lost | fixed: after a failure every other draft counts as unsaved |
| Z2 | The error of a failed save disappears with the timer of the save before it | fixed |
| Z3 | A failed draft is sent again once when a change from another tab is merged in | accepted: harmless |
| Z4 | A settings read that started before a save and is answered after it brings the old row back; a value adopted from another tab during a save counts as an edit | accepted: both need two page events within the time of one request |

The same reviewer read the last fixes again: they hold, no save loop, and a Start always proceeds or says why not.

| # | Finding | State |
|---|---|---|
| Z5 | After a lost answer, a refetch that lands during the second save can still bring the stored amount back | accepted: a lost answer and a refetch within one request |
| Z6 | After a failed save, a change adopted from another page can be written back once | accepted: it writes the value just read |

The tests of Y1, Y3, Y4, Z1 and Z2 fail without their fixes. In the browser, with the save held for 1.5 s: plus, then minus, shows and stores the old amount.
