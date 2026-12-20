// AUTO-GENERATED — do not edit by hand.
// Source: app/services/threat_check_rules.py
// Regenerate with: uv run python scripts/gen_threat_check_ts.py

// D-55 material test: forced net win that makes a threat (pawn units)
export const THREAT_MIN_MATERIAL = 1;
// D-62 material test: slack below the heaviest forced win
export const THREAT_MATERIAL_TIER_MARGIN = 1;
// D-55 material test: plies searched after the threat move
export const THREAT_LINE_DEPTH = 3;
// D-55 material test: plies of captures played out
export const MATERIAL_SEARCH_QUIESCENCE_PLIES = 8;
// D-55 material test: check extensions per line
export const MATERIAL_SEARCH_CHECK_EXTENSIONS = 2;
// D-55 material test: node budget (no question past it)
export const MATERIAL_SEARCH_NODE_CAP = 300_000;
// D-55 engine test: a threat costs the player at least this ES
export const THREAT_ES_DROP = 0.15;
// D-55 engine test: and this much more than the last line
export const THREAT_STANDOUT_ES_MARGIN = 0.15;
// D-22: node budget of the null-move search
export const THREAT_SEARCH_NODES = 400_000;
// D-22: MultiPV lines of the null-move search
export const THREAT_SEARCH_MULTIPV = 4;
// D-18, D-56: no question below this player ES
export const QUESTION_ES_LOW = 0.3237883625149461;
// D-18, D-56: no question above this player ES
export const QUESTION_ES_HIGH = 0.7511255009383484;
// D-11: seconds per question
export const QUESTION_SECONDS = 12;
// D-09: animation per game move before a question's clock starts
export const MOVE_ANIMATION_MS = 400;
// 283 D-19: an answer's feedback hold before the next moves play
export const FEEDBACK_HOLD_MS = 1200;
// D-12: correct threat arrow
export const THREAT_POINTS = 3;
// D-70: an arrow on a smaller threat next to a bigger one
export const SMALLER_THREAT_POINTS = 1;
// D-12: correct 'No threat'
export const NO_THREAT_POINTS = 1;
// D-16: accepted answer on an unclear position
export const UNCLEAR_POINTS = 1;
// 282 D-33: a good or decent move after the last question
export const BETTER_MOVE_POINTS = 1;
