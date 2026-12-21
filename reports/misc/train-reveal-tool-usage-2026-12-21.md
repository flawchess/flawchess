# Train puzzle reveal: how users use the solution tools (2026-12-21)

Question: do users know the tools on the personalized puzzle solution screen (line chips,
stepping through lines, free moves on the board, Analyze), and is there anything to fix?

**Answer: users know the tools and use them when they have a reason to. Nothing on the
solution page needs to change based on this data.**

## Data

- Source: prod `drill_solves.telemetry` (the review flush, one cumulative record per reveal).
- Window: 2026-10-05 to 2026-12-20; chip numbers from 2026-10-08 (telemetry schema v2, when
  the chip reveal shipped).
- 19,880 reveals from 252 users (18,919 v2 reveals from 240 users). Owner account (user 28)
  excluded.
- Counter meanings (see `ReviewTelemetry` in `app/schemas/train.py`):
  - `review_line_steps`: steps through the move tree: prev/next buttons, move-list taps and
    arrow keys together. The buttons alone cannot be isolated.
  - `review_board_moves`: moves played by hand on the board (Stockfish-row clicks excluded).
  - `review_chips_selected`: distinct chips selected beyond the default Move chip, by tap or
    by a hand-played move that matches a chip's line from the puzzle position.
  - `review_analyze_opened`: Analyze was opened from the reveal.

## Overall usage

| Tool | Share of reveals | Users who ever used it | Regular users (≥20 reveals) who ever used it | Median user's rate |
|---|---|---|---|---|
| Switch chip (reveals with 2+ chips) | 25.9% | 83% | 94% | 45% |
| Step through a line | 19.6% | 71% | 89% | 22% |
| Free moves on the board | 15.3% | 68% | 86% | 17% |
| Analyze | 2.8% | 43% | 66% | 0% (0.5% for regulars) |

- 93% of reveals show at least two chips (2.3 on average when there are two or more).
- When used: a median of 6–10 line steps, 3–5 board moves, 1 extra chip.
- About 11% of reveals create a new sideline: a move off every line already shown.
- The median time on the reveal is 7–8 s, down from 10 s in early October.
- Weekly trend: stepping stays flat at about 17–21% of reveals. Free moves grew from 6% of
  reveals (first week of October) to 18–20% (December).

## Discovery

Regular users (≥20 v2 reveals, n = 64):

| First use of | Median reveal number |
|---|---|
| Chip switch | 2 |
| Line step | 2 |
| Free move | 5 |
| Analyze (among users who opened it) | 14.5 |

98% of regular users used at least one tool. Users find the controls within their first few
puzzles, so this is not a discoverability problem.

## Usage depends on whether the answer was right

| | Wrong answer (desktop / phone) | Correct answer (desktop / phone) |
|---|---|---|
| Switched chip | 54% / 46% | 15% / 18% |
| Stepped a line | 36% / 29% | 14% / 16% |
| Free moves | 38% / 29% | 11% / 9% |
| Analyze | 3.2% / 5.9% | 1.2% / 2.3% |
| No interaction | 37% / 44% | 77% / 74% |
| Median time on the reveal | 15 s / 14 s | 6 s / 7 s |

The phone verdict strip is expanded on about 12% of phone reveals.

## Interpretation

- **The tools are found and used where they help.** After a correct answer three quarters
  of reveals are a quick glance: there is nothing to learn from a move the user already
  found. After a wrong answer engagement more than doubles and time on the reveal doubles.
- **No interaction after a wrong answer is not a loss.** The reveal draws every chip's first
  move as a colored arrow mapped to its chip, so the best move is visible without a tap.
  Those users spend about 14–15 s (median) reading the board.
- **Chip switches are a strong signal.** Chips are not needed to see the moves, only to play
  a line out. About half of wrong answers lead to one, which is high use for an optional
  control.
- **Analyze is a deep tool used by power users** (about 3% of reveals, used most after wrong
  answers). It doesn't need more prominence: it would compete with the chips, which do the
  same job with less friction.
- **Phone vs desktop:** phone users do slightly less after a wrong answer (44% vs 37% no
  interaction). They open Analyze more often than desktop users. The gap is too small to act
  on.

## Recommendation

No changes. Don't add tours, nudges or more prominence for the solution tools, and don't
remove or merge any of them: all four have real use.

## Limits

- The counters can't tell careful reading of a still board apart from skipping. The time on
  the reveal is the only proxy.
- The regular-user cohort is small (64–70 users), so treat its numbers as directional.
- Line steps can't be split into button presses, list taps and arrow keys. A chip switch
  can't be split into taps and line-matching moves.
- Analyze records only that it was opened, not what the user did afterwards.
