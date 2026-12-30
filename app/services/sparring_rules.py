"""Threshold registry of Sparring (Phase 288, SEED-261204-eji).

The single home of every number of the mode: which turns have a routine, the points, the banking
rules, the daily goal and the live engine budget. The threat rules themselves are Threat Check's
(`threat_check_rules.py`). `scripts/gen_sparring_ts.py` mirrors the values the client needs into
`frontend/src/generated/sparring.ts`; CI blocks drift. No I/O, constants only.
"""

from __future__ import annotations

from typing import Final, Literal

from app.services.flaws_service import BLUNDER_DROP, INACCURACY_DROP, MISTAKE_DROP
from app.services.threat_check_rules import (
    NO_THREAT_POINTS,
    SMALLER_THREAT_POINTS,
    THREAT_POINTS,
    THREAT_SEARCH_NODES,
    UNCLEAR_POINTS,
)
from app.services.train_score import GUESS_POINTS, MOVE_TIER_POINTS

# ---------------------------------------------------------------------------
# Which turns have a routine (D3, D-11, D-12)
# ---------------------------------------------------------------------------

# D-56: no routine before this ply (0-based, so from move 6 for White and Black alike). Earlier than
# Threat Check's `MIN_QUESTION_PLY` (move 9): a game waits for its first question, a drill does not.
ROUTINE_FROM_PLY: Final[int] = 10

# ---------------------------------------------------------------------------
# Points (D3, D4, D5). Threat: as in the drill.
# ---------------------------------------------------------------------------

SPARRING_THREAT_POINTS: Final[int] = THREAT_POINTS
SPARRING_SMALLER_THREAT_POINTS: Final[int] = SMALLER_THREAT_POINTS
SPARRING_NO_THREAT_POINTS: Final[int] = NO_THREAT_POINTS
SPARRING_UNCLEAR_POINTS: Final[int] = UNCLEAR_POINTS
# D4: as in Personalized Puzzles, 1 for the guess and 2 / 1 / 0 for the move. D-92: the move scores at
# critical positions only.
CRITICAL_GUESS_POINTS: Final[int] = GUESS_POINTS
CRITICAL_MOVE_MAX_POINTS: Final[int] = MOVE_TIER_POINTS["good"]
# D5: a move that is no blunder. Only in a game without the threat check (D-90).
SAFE_MOVE_POINTS: Final[int] = 1
# D-90 (was D-85): a blunder takes back what the turn earned, and the turn counts at least this many
# possible points, as a missed threat does.
BLUNDER_LOST_POINTS: Final[int] = 3
# D-67: moves taken back that are stored for one turn, the first ones. Nobody needs more; the cap keeps
# a player who tries out everything from sending an endless list.
MAX_TAKEN_BACK: Final[int] = 20

# ---------------------------------------------------------------------------
# The critical question (D4)
# ---------------------------------------------------------------------------

# A position is critical when the best move is at least this much expected score ahead of the
# second (Personalized Puzzles' `SHARP_GAP_ES`, which is the same threshold).
CRITICAL_GAP_ES: Final[float] = MISTAKE_DROP
# D-97: below this gap the second move is good too (`MOVE_GOOD_MAX_DROP`), so "several" is right. From
# here up to `CRITICAL_GAP_ES` neither answer is, and the question is not asked.
SEVERAL_GOOD_GAP_ES: Final[float] = INACCURACY_DROP
# Share of the positions with several good moves that get the question as a decoy. D-92 (was 0.25):
# about 2 decoys for each critical position. It came to almost 5 in the owner's games, and "several"
# every time was right in 83%.
CRITICAL_DECOY_SHARE: Final[float] = 0.15
# The tiers of the move after the question, as in Personalized Puzzles: expected score lost against
# the best move, below the first is good, below the second an inaccuracy.
MOVE_GOOD_MAX_DROP: Final[float] = INACCURACY_DROP
MOVE_INACCURACY_MAX_DROP: Final[float] = MISTAKE_DROP
# D5: the project's blunder threshold.
MOVE_BLUNDER_DROP: Final[float] = BLUNDER_DROP

# ---------------------------------------------------------------------------
# Banking (D10)
# ---------------------------------------------------------------------------

# "Past 5 for either side", in centipawns; a forced mate is past it too. D-88 (was 800): rook and bishop
# against a bare king were graded 530 to 565 until the mate was in sight, so the questions never stopped.
DECIDED_EVAL_CP: Final[int] = 500
# The points are banked at the second such turn in a row.
DECIDED_TURNS_TO_BANK: Final[int] = 2
# D-99: but not before this many scored turns, for either side. Otherwise a quick win offers few points, or
# too few for a belt. The median win against a bot that counts for the boards has about 18 (prod).
MIN_SCORED_TURNS_TO_BANK: Final[int] = 15
# D-58 (was 40). On prod 3% of the bot games of 20 moves or more have more undecided moves from
# move 6 on.
MAX_SCORED_TURNS: Final[int] = 50

# ---------------------------------------------------------------------------
# Daily goal and boards (D7, D8, D-23)
# ---------------------------------------------------------------------------

# A game the player resigns before this move does not count to the goal.
GOAL_MIN_RESIGN_MOVE: Final[int] = 10
# A game counts on the boards when the bot is at most this much weaker than the player.
BOARD_MAX_RATING_DEFICIT: Final[int] = 250
# The same for a rating that is only estimated from bot games: the bot has to be as strong as the player. The
# estimate is about 110 points off, and one that is too low would let easier bots count than for the others.
BOARD_MAX_RATING_DEFICIT_ESTIMATED: Final[int] = 0
# D-54: bots from this rating up always count. It is the label of the top row ("2400+"), a lower
# limit: how strong those bots are is not known, and nobody can pick a stronger one.
BOARD_ALWAYS_COUNTS_FROM: Final[int] = 2400
# Games a week from which the Score % is ranked.
SCORE_QUALIFY_MIN_GAMES: Final[int] = 3
# D-47: a game counts there in full from this many possible points; shorter ones add up to full
# ones. A whole game offers about that or more (20 while a safe move earned a point, 14 until D-92 took
# the points off the moves at decoys): 6 to 7 scored turns. Without it, three games left after one right answer each ranked first with 100%.
SCORE_FULL_GAME_POINTS: Final[int] = 11
# D6: the slowest-first presets offered, 10+0 and slower. Seconds of base time.
MIN_BASE_SECONDS: Final[int] = 600

# ---------------------------------------------------------------------------
# A rating from bot games, for players without one from imported games
# ---------------------------------------------------------------------------

# Measured on prod, 2026-12-30: for the 16 players with this many games and an imported rating the estimate
# is 3 points below it on average, by 110 in either direction. With 20 games it is by 175.
BOT_RATING_MIN_GAMES: Final[int] = 30
# The latest games that count. More change nothing (as above), and the player may have improved.
BOT_RATING_MAX_GAMES: Final[int] = 100
# Shorter games are mostly given up, not lost. As in `scripts/sparring/bot_strength.py`.
BOT_RATING_MIN_PLIES: Final[int] = 20
# What is assumed before the first game. It keeps the estimate finite for a player who won or lost them all.
BOT_RATING_PRIOR_MEAN: Final[float] = 1500.0
BOT_RATING_PRIOR_SD: Final[float] = 350.0

# ---------------------------------------------------------------------------
# Belts (Phase 291, SEED-261228-b3t)
# ---------------------------------------------------------------------------

# Everyone starts with the white belt (D-12): it is not on the ladder and never stored.
BeltColor = Literal["yellow", "orange", "green", "blue", "purple", "red", "brown", "black"]
# The ladder of every row of bots, with the Score % a win needs, from the lowest. The game also needs
# all three checks and `SCORE_FULL_GAME_POINTS` possible points.
BELT_LADDER: Final[tuple[tuple[BeltColor, int], ...]] = (
    ("yellow", 60),
    ("orange", 65),
    ("green", 70),
    ("blue", 75),
    ("purple", 80),
    ("red", 85),
    ("brown", 90),
    ("black", 95),
)
# D-03: after this long a win is judged without the grades that never came.
BELT_GRADE_WAIT_S: Final[float] = 600.0

# ---------------------------------------------------------------------------
# Live grading (D2, D-16)
# ---------------------------------------------------------------------------

# The player's position and the played move are searched at the grader's budget.
POSITION_SEARCH_NODES: Final[int] = THREAT_SEARCH_NODES
POSITION_SEARCH_MULTIPV: Final[int] = 2
# The veto's searches (about one position in ten needs them). The drill spends 1.5M nodes
# (THREAT_VETO_NODES), 3 s on the dev box: too slow while somebody waits. A key within about 0.02
# expected score of the veto's bar can therefore differ from the drill's.
LIVE_VETO_NODES: Final[int] = 600_000
# Wall-clock guard per search, against a hung or starved worker.
LIVE_SEARCH_TIMEOUT_S: Final[float] = 6.0
# Node cap of the live material search, about 2 s; the drill has 300,000 (MATERIAL_SEARCH_NODE_CAP).
# On 945 positions of stored games 5% hit it. Where the search found no threat by then (about 1%), it can
# have missed one, so both answers count; a threat it found is a threat (D-62).
LIVE_MATERIAL_NODE_CAP: Final[int] = 80_000
# After this long a question stays unscored and the game goes on.
ANSWER_WAIT_LIMIT_MS: Final[int] = 3_000
# The server gives up this much earlier, so that its answer reaches the client in time.
ANSWER_WAIT_NETWORK_MARGIN_MS: Final[int] = 300
# Workers of the shared pool kept free of background searches while somebody plays, and for how
# long after each live request.
RESERVED_WORKERS: Final[int] = 2
RESERVATION_SECONDS: Final[float] = 180.0
