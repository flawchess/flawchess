# Threat Check: why few own blunders become a sequence, and two rule changes (2026-12-20)

Source: dev database, one account (user 28, 9,504 player-side blunders from ply 16 on in fully
evaluated games). Each run drew 2,500 of them at random and ran the builder's own checks; the
engine stage ran the production grader (`EngineGrader`, 4 engines) on a random sample of the
candidates that reach a search. One account and samples of 70 to 200 per group: each build rate
is good to about 10 points. Prod agrees on the overall rate: 1,431 windows stored against 4,665
rejected anchors (23% of the searched candidates) on 2026-12-20.

## Where blunders dropped out under rules version 5

Per 100 blunders:

| Stage | Reason | Blunders |
|---|---|---|
| Before any search | Eval above +3 before the blunder | 28 |
| | An earlier mistake or blunder of the player within the two moves before | 20 |
| | Eval below -2 before the blunder | 8 |
| | Player in check at the blunder | 5 |
| | The positions before it are in check or outside the eval band | 5 |
| | Too close to the ply floor (16) | 4 |
| After the search (30 left) | A threat existed, but the game punished the blunder with another move | 12 |
| | No threat before the blunder | 8 |
| | Verdict unclear | 4 |
| Built | | 6 |

## Variants measured

"Build rate" is that of the newly admitted candidates only (70 searched per group).

| Rule | Reach a search (per 100) | Build rate | Built per 100 |
|---|---|---|---|
| Version 5 | 29 | 21% | 6.3 |
| Eval cap +4.5 | 38 | 23% | 8.4 |
| Eval cap +6 | 44 | 16% (the slice from +4.5 to +6) | 9.2 |
| Two questions per window instead of three | 39 | 14% | 7.7 |
| Lead stops at earlier blunders only, not mistakes | 37 | 27% | 8.3 |
| Lead does not stop at earlier flaws | 54 | 29% | 13.2 |

- Between +4.5 and +6 the anchor verdict is "unclear" for 27% of the searched candidates, against
  9% below +3 and 16% between +3 and +4.5. That is the flat expected score the band exists for.
- A cap on the eval after the blunder (below +3) instead of before it admits almost the same set
  as a cap of +6 before it: a blunder is a drop of 0.15 expected score, so from +6 it always
  lands below +3. Only 2 more per 100 come from above +6.

## What was changed (rules version 6)

1. `QUESTION_MAX_EVAL_CP = 450`: questions up to an eval of +4.5 (was Blunder Check's +3).
2. The lead questions no longer stop at an earlier flaw of the responder.
3. `MAX_PLAYED_THROUGH_MOVES = 2`: the lead stops at a run of more than two responder moves
   without a question. The flaw stop used to end the walk before a long decided stretch.
   Without it and without this bound, 8 of 100 candidates had three or more such moves between
   two questions and 4 of 100 six or more (2 and 1 of 100 under version 5).

Measured with the changed code (2,500 drawn, 200 searched): 61 of 100 reach a search, 22% of
those build, about 13.5 windows per 100 blunders (6.3 before). No built window plays more than
two moves through between two questions. Of the lead questions in the built windows, 6% were
unclear (17 of 264 over two runs; not measured under version 5).

## The own share of a session

Prod on 2026-12-20, before any of this: 120 of 417 played windows were own (29%) against the
50% of `OWN_ORIGIN_SHARE`. Guests play the pool only (46 windows, by design). Registered trainers
at a size of 3 to 6 had 42% own, at 9 to 18 27%: a preparation drew one batch of 120 candidates
and built 3 to 6 own windows from it, whatever the plan asked for.

The preparation now draws up to `MAX_OWN_PREP_BATCHES` (4) batches within the same search budget
and draws no candidate twice in a run. With the rules of version 6 a dry run on the same account
(nothing written, 4 runs, 9 own windows wanted as for a size of 18) built 9 of 9 from the first
batch each time, with 45 to 61 searches in 29 to 48 s on 4 engines. The further batches are for
trainers with fewer usable blunders and for a supply that has been played down.

Not done, on purpose: storing the candidates that fail the engine-free checks. Under version 6
they are 39 of 100, not 70, so a batch of 120 still holds about 16 that build; and a stored
rejection carries no rules version, so a rule change like the ones above could not reach them.

## Two windows of one game

The flaw stop had also kept the windows of one game apart. Without it the window of a later
blunder can walk back over an earlier blunder that ends a window of its own, so a trainer would be
asked the same positions twice (found by the code review). Model on all 9,504 own blunders of the
same account, engine-free, each candidate that reaches a search building with the measured 23%:

| Rule | Lifetime windows | |
|---|---|---|
| Overlap allowed | 1,350 | 13% of them share a position with another window of the game |
| No overlap with a stored window (built) | 1,255 | 93% |
| One window per game | 1,121 | 83% |
| Lead stops at an earlier blunder that could end a window | 1,058 | 78% |
| Lead stops at every earlier own blunder | 999 | 74% |

Built: a blunder inside a window stored for the same audience (the trainer, or the pool) is no
candidate, and the lead questions of a new window start above the stored window below its anchor.
The stateless rules lose more because they stop at every blunder that could end a window, and
about a quarter of those ever do. Windows of older rules that are still stored (played ones) count.

## After a deploy

The 1,200 pool windows of version 5 are no longer served. Until `scripts/threat_check/fill_pool.py
--db prod --execute` has run from the deployed checkout, the in-app refill builds a trainer's band
on the API server. Rejected anchors carry no rules version and stay rejected. Nearly every rejection
rests on the anchor's own verdict, which the changes above do not alter for a position that was
already eligible; the few rejected for too few gradable lead questions (1 of 70 searched) stay
out although they might build now.
