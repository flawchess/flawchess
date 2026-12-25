// AUTO-GENERATED — do not edit by hand.
// Source: app/services/sparring_rules.py
// Regenerate with: uv run python scripts/gen_sparring_ts.py

// D-56: no routine before this ply (0-based)
export const ROUTINE_FROM_PLY = 10;
// D3: correct threat arrow
export const SPARRING_THREAT_POINTS = 3;
// D-13: an arrow on a smaller threat next to a bigger one
export const SPARRING_SMALLER_THREAT_POINTS = 1;
// D3: correct 'No threat'
export const SPARRING_NO_THREAT_POINTS = 1;
// D4: the guess, one critical move or several
export const CRITICAL_GUESS_POINTS = 1;
// D4: the best move after the question
export const CRITICAL_MOVE_MAX_POINTS = 2;
// D5: a move that is no blunder
export const SAFE_MOVE_POINTS = 1;
// D-67: moves taken back that are stored for one turn
export const MAX_TAKEN_BACK = 20;
// D10: scored moves a game at most
export const MAX_SCORED_TURNS = 50;
// D7: a game resigned before this move does not count to the goal
export const GOAL_MIN_RESIGN_MOVE = 10;
// D8: a bot weaker than the player by more does not count
export const BOARD_MAX_RATING_DEFICIT = 200;
// D-54: bots from this rating up always count
export const BOARD_ALWAYS_COUNTS_FROM = 2400;
// D-23: games a week from which the Score % is ranked
export const SCORE_QUALIFY_MIN_GAMES = 3;
// D6: base time of the fastest time control
export const MIN_BASE_SECONDS = 600;
// D2: after this long a question stays unscored
export const ANSWER_WAIT_LIMIT_MS = 3000;
