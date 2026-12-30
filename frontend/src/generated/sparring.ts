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
// D4, D-92: the best move at a critical position
export const CRITICAL_MOVE_MAX_POINTS = 2;
// D-67: moves taken back that are stored for one turn
export const MAX_TAKEN_BACK = 20;
// D-99: scored moves before a decided game is banked
export const MIN_SCORED_TURNS_TO_BANK = 15;
// D10: scored moves a game at most
export const MAX_SCORED_TURNS = 50;
// D7: a game resigned before this move does not count to the goal
export const GOAL_MIN_RESIGN_MOVE = 10;
// D8: a bot weaker than the player by more does not count
export const BOARD_MAX_RATING_DEFICIT = 250;
// the same for a rating estimated from bot games
export const BOARD_MAX_RATING_DEFICIT_ESTIMATED = 0;
// bot games from which a rating is estimated
export const BOT_RATING_MIN_GAMES = 30;
// D-54: bots from this rating up always count
export const BOARD_ALWAYS_COUNTS_FROM = 2400;
// D-23: games a week from which the Score % is ranked
export const SCORE_QUALIFY_MIN_GAMES = 3;
// D-92: possible points of a full game, the least a belt needs
export const SCORE_FULL_GAME_POINTS = 11;
// Phase 291: the belts of a row from the lowest, with the Score % a win needs
export const BELT_LADDER = [['yellow', 60] as const, ['orange', 65] as const, ['green', 70] as const, ['blue', 75] as const, ['purple', 80] as const, ['red', 85] as const, ['brown', 90] as const, ['black', 95] as const] as const;
// D6: base time of the fastest time control
export const MIN_BASE_SECONDS = 600;
// D2: after this long a question stays unscored
export const ANSWER_WAIT_LIMIT_MS = 3000;
