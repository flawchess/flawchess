# Phase 288 review findings (2026-12-24)

Two independent reviewers with a fresh context: backend (scoring, migration, concurrency) and frontend (clock, routine,
regular bot games, Train page). State: `open`, `fixed`, `accepted` (left as it is, reason given), `owner` (a decision for the
owner).

## Frontend

| # | Finding | State |
|---|---|---|
| F1 | A game left before its first move (or during the engine download) is lost, and its slot is used | open |
| F2 | A game finished offline as the day's last one is never sent from Train: the card has no button | open |
| F3 | A late `/move` answer after the end writes the routine half again: a finished game shows "Resume" | open |
| F4 | A lost start response uses up the slot: the second tap sends a new uuid | open |
| F5 | Closing the result dialog early leaves the Today card stale and the queue entry behind | open |
| F6 | Leaving inside the app gives the thinking time back (regular bot games too) | open |
| F7 | A late `/turn` answer sets the shown points back | open |
| F8 | Drawing a capture with two taps leaves the own piece on the target square selected | open |
| F9 | Expected refusals of a start go to Sentry | open |
| F10 | "You are offline" shown for every store error, also 422 | open |
| F11 | Moves not delivered by the end of the game lose their points, while the dialog says it "counts" | open |
| F12 | A running game cannot be resumed from the card once Sparring is switched off | open |
| F13 | The puzzle grading engine stays alive during a Sparring game: one more wasm memory on iPhones | open |
| F14 | "Review the threats" opened while grades are pending keeps the incomplete list for the session | open |
| F15 | Two tabs on one game overwrite each other's save | open |
| F16 | A hidden tab stops the clock, also in this ranked mode | owner |

## Backend

| # | Finding | State |
|---|---|---|
| B1 | A re-sent older move shortens the stored game; the current turn is then graded on the wrong board | open |
| B2 | A real smaller threat counts as wrong when the main threat was too hard to ask for | open |
| B2b | Against D-24, a capped material search can still show a wrong verdict | open |
| B3 | The Score % board qualifies on three games with one scored turn each | open |
| B4 | Board points and summary differ when grades arrive out of order around banking | open |
| B5 | A game that holds a broken helper pool can shut down its healthy replacement | open |
| B6 | The first game after a restart blocks the event loop for 0.6 s | open |
| B7 | D-31 (named bots only) is not enforced on the server | open |
| B8 | Goal raised after an early resignation: the day can end without a slot left | open |
| B9 | `gave_up` after a wrong verdict gains points (modified client) | open |
| B10 | `/move` for an earlier ply accepts a move the stored game does not have | open |
| B11 | `bot_rating` taken on trust; an old Library game's uuid can complete the day | open |
| B12 | A game over midnight can lose the streak (existing late-completion rule) | open |
| B13 | `/turn` has no rate limit; an unknown game reserves two workers | open |
| B14 | Migration takes a short SHARE ROW EXCLUSIVE lock on `games` and `users` | open |
| B15 | A move after the weekly grace adds points to a turn answered before it | open |
