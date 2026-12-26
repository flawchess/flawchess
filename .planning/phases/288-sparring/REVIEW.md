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
