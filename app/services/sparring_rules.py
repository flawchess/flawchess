"""Threshold registry of Sparring (Phase 288, SEED-261204-eji).

The single home of every number of the mode: which turns have a routine, the points, the banking
rules, the daily goal and the live engine budget. The threat rules themselves are Threat Check's
(`threat_check_rules.py`). `scripts/gen_sparring_ts.py` mirrors the values the client needs into
`frontend/src/generated/sparring.ts`; CI blocks drift. No I/O, constants only.
"""

from __future__ import annotations

from typing import Final

from app.services.flaws_service import BLUNDER_DROP, INACCURACY_DROP, MISTAKE_DROP
from app.services.threat_check_rules import (
    MIN_QUESTION_PLY,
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

# D-11: no routine before this ply (0-based, so from move 9 for White and Black alike).
ROUTINE_FROM_PLY: Final[int] = MIN_QUESTION_PLY

# ---------------------------------------------------------------------------
# Points (D3, D4, D5). Threat: as in the drill.
# ---------------------------------------------------------------------------

SPARRING_THREAT_POINTS: Final[int] = THREAT_POINTS
SPARRING_SMALLER_THREAT_POINTS: Final[int] = SMALLER_THREAT_POINTS
SPARRING_NO_THREAT_POINTS: Final[int] = NO_THREAT_POINTS
SPARRING_UNCLEAR_POINTS: Final[int] = UNCLEAR_POINTS
# D4: as in Personalized Puzzles, 1 for the guess and 2 / 1 / 0 for the move.
CRITICAL_GUESS_POINTS: Final[int] = GUESS_POINTS
CRITICAL_MOVE_MAX_POINTS: Final[int] = MOVE_TIER_POINTS["good"]
# D5: a move that is no blunder.
SAFE_MOVE_POINTS: Final[int] = 1

# ---------------------------------------------------------------------------
# The critical question (D4)
# ---------------------------------------------------------------------------

# A position is critical when the best move is at least this much expected score ahead of the
# second (Personalized Puzzles' `SHARP_GAP_ES`, which is the same threshold).
CRITICAL_GAP_ES: Final[float] = MISTAKE_DROP
# Share of the other positions that get the question as a decoy. About 2 critical positions and 4
# decoys a game, so "one" is right about one time in three.
CRITICAL_DECOY_SHARE: Final[float] = 0.25
# The tiers of the move after the question, as in Personalized Puzzles: expected score lost against
# the best move, below the first is good, below the second an inaccuracy.
MOVE_GOOD_MAX_DROP: Final[float] = INACCURACY_DROP
MOVE_INACCURACY_MAX_DROP: Final[float] = MISTAKE_DROP
# D5: the project's blunder threshold.
MOVE_BLUNDER_DROP: Final[float] = BLUNDER_DROP

# ---------------------------------------------------------------------------
# Banking (D10)
# ---------------------------------------------------------------------------

# "Past 8 for either side", in centipawns; a forced mate is past it too.
DECIDED_EVAL_CP: Final[int] = 800
# The points are banked at the second such turn in a row.
DECIDED_TURNS_TO_BANK: Final[int] = 2
# Owner: may be too few, start with it. On prod 4% of the bot games have more undecided moves.
MAX_SCORED_TURNS: Final[int] = 40

# ---------------------------------------------------------------------------
# Daily goal and boards (D7, D8, D-23)
# ---------------------------------------------------------------------------

# A game the player resigns before this move does not count to the goal.
GOAL_MIN_RESIGN_MOVE: Final[int] = 10
# A game counts on the boards when the bot is at most this much weaker than the player.
BOARD_MAX_RATING_DEFICIT: Final[int] = 200
# How far above its label a bot plays, by the stored games against humans: the low end of the
# estimates in `reports/bots/bot-strength-2026-12-24.md`. (label from, points added), ascending.
# Set it to zero in the commit that relabels the bots.
BOARD_BOT_RATING_CORRECTION: Final[tuple[tuple[int, int], ...]] = (
    (875, 100),
    (1475, 300),
    (1700, 500),
)
# Games a week from which the Score % is ranked.
SCORE_QUALIFY_MIN_GAMES: Final[int] = 3
# D-47: a game counts there in full from this many possible points; shorter ones add up to full
# ones. A whole game offers 20 to 90. Without it, three games left after one right answer each ranked
# first with 100%.
SCORE_FULL_GAME_POINTS: Final[int] = 20
# D6: the slowest-first presets offered, 10+0 and slower. Seconds of base time.
MIN_BASE_SECONDS: Final[int] = 600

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
# On 945 positions of stored games 5% hit it. Their key can miss a threat, so both answers count.
LIVE_MATERIAL_NODE_CAP: Final[int] = 80_000
# After this long a question stays unscored and the game goes on.
ANSWER_WAIT_LIMIT_MS: Final[int] = 3_000
# The server gives up this much earlier, so that its answer reaches the client in time.
ANSWER_WAIT_NETWORK_MARGIN_MS: Final[int] = 300
# Workers of the shared pool kept free of background searches while somebody plays, and for how
# long after each live request.
RESERVED_WORKERS: Final[int] = 2
RESERVATION_SECONDS: Final[float] = 180.0
