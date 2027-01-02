/**
 * Mirrors the `Payload` TypedDict in `app/services/activity_queries.py` — the
 * full Activity Pulse dataset served by `GET /api/admin/activity/stats`.
 *
 * Row arrays are heterogeneous (a mix of dates, counts, and labels per row,
 * matching the raw SQL result shape), so they type as tuples of
 * `string | number | null` rather than a named interface per row — the same
 * shape pages/activity/render.js destructures positionally.
 */

import type { FeedbackSource } from '@/types/feedback';
import type { DisagreeReason } from '@/types/disagreeReport';

/**
 * The four presets the global time-range filter offers. Mirrors
 * `app.services.activity_queries.RangeKey`. These are the only preset keys:
 * an explicit start/end pair is not a fifth preset; it is reported back as
 * `ActivitySelectedRange`'s extra "custom" value.
 */
export type ActivityRangeKey = 'all' | 'd90' | 'd30' | 'd7';

/**
 * What the payload's `range` field reports back: the four presets, plus
 * "custom" when the caller supplied an explicit start/end pair instead of a
 * preset key. Mirrors `app.services.activity_queries.SelectedRange`.
 */
export type ActivitySelectedRange = ActivityRangeKey | 'custom';

/** Who left a feedback or a report. */
export interface ActivityAuthor {
  user_id: number;
  /** Lichess username, else chess.com, else "Anonymous". */
  username: string;
}

/** One feedback submission, `FeedbackRow` in app/services/activity_feedback.py. */
export interface FeedbackRow extends ActivityAuthor {
  id: number;
  /** YYYY-MM-DD. */
  day: string;
  text: string;
  /** 1-5 stars, null when none was given. */
  rating: number | null;
  /** Path and query as the client sent them, so not trusted as a link target. */
  page_url: string;
  source: FeedbackSource;
}

/** What a reported Sparring turn was graded on besides its threat. */
export interface SparringTurnFacts {
  points_scored: number;
  points_possible: number;
  /** "One critical move" (true) or several; null without the question. */
  guessed_one: boolean | null;
  is_critical: boolean | null;
  /** In SAN; null when the game ended before the move. */
  move: string | null;
  best_move: string | null;
  /** Expected score the move cost, 0 to 1. */
  move_drop: number | null;
}

/** One "Disagree?" report, `DisagreeReportRow` in app/services/activity_disagree_reports.py. */
export interface DisagreeReportRow extends ActivityAuthor {
  id: number;
  source: 'threat_check' | 'sparring';
  /** YYYY-MM-DD. */
  day: string;
  reason: DisagreeReason;
  comment: string | null;
  /** Rules version of the key the player saw (null: no threat was graded), and whether it is still the current one. */
  rules_version: number | null;
  rules_current: boolean;
  /** null once the game is deleted. */
  game_id: number | null;
  /** Game ply of the solver's move at the question; the position is the board before it. */
  ply: number;
  player: 'white' | 'black';
  fen: string;
  /** The board after the player passes, the opponent to move; null when no threat was graded. */
  pass_fen: string | null;
  verdict: 'none' | 'unclear' | 'threat' | null;
  /** Accepted moves in SAN, empty for a "none" verdict. */
  key: string[];
  /** The drawn arrow in SAN, null for "No threat" and a timeout. */
  arrow: string | null;
  result:
    | 'caught'
    | 'correct_none'
    | 'accepted_unclear'
    | 'missed'
    | 'wrong_arrow'
    | 'false_alarm'
    | 'timeout'
    | 'smaller_threat'
    | null;
  /** null for Threat Check. */
  turn: SparringTurnFacts | null;
}

/** Where a new guest came from. Mirrors `GuestSource` in app/services/activity_trends.py. */
export type ActivityGuestSource = 'all' | 'search' | 'direct' | 'other';

export interface ActivityStatsPayload {
  generated_at: string;
  promoted_since: string;
  /**
   * `RETAINED_FACTS_SINCE`: accounts purged before this date have no retained import facts and
   * are left out of the funnel (`purged_excluded` counts them). A server older than this key
   * omits it.
   */
  facts_since?: string;
  range: ActivitySelectedRange;
  data_start: string;
  days: string[];
  window_start_index: number;
  last_complete_index: number;
  /** One row per user and day, `fetch_activity`: [user, day_index, is_guest, hours, is_entrant, from_guest]. */
  activity: number[][];
  /**
   * Weekly user flow, `fetch_growth_accounting`: [week_end, is_guest 0/1, new, retained,
   * resurrected, churned]. Full 7-day weeks counted back from the last complete day, oldest
   * first, one row per audience per week.
   */
  growth: (string | number)[][];
  /**
   * Week-N retention by entry month, `fetch_cohort_retention`: [cohort 'YYYY-MM', from_guest 0/1,
   * week_n, eligible, active]. Weeks nobody is eligible for yet are absent.
   */
  cohort_retention: (string | number)[][];
  /**
   * Guests who register within a day, by two-week entry group, `fetch_guest_registration`:
   * [group_start, source, guests, registered, ci_low, ci_high]. Ignores the selected range. A
   * server older than this key omits it.
   */
  guest_registration?: (string | number | null)[][];
  /**
   * Established registered users who came back a week later, `fetch_returning_users`:
   * [week_end, active the week before, returned, ci_low, ci_high]. Ignores the selected range. A
   * server older than this key omits it.
   */
  returning_users?: (string | number | null)[][];
  signups: (string | number | null)[][];
  /** Bot games per day, `fetch_bot_games`: [day, games, users, avg_elo, human_wins, draws, sparring]. */
  bot: (string | number | null)[][];
  /**
   * Personalized Puzzles sessions per day, `fetch_train`: [day, sessions, users, completed,
   * abandoned, open, puzzles_served]. Never-started sessions are excluded.
   */
  train: (string | number | null)[][];
  /**
   * Completed Train sessions (both modes) per day by account age, `fetch_train_tenure`:
   * [day, under 7 days, 7-29 days, 30+ days].
   */
  train_tenure: (string | number)[][];
  train_funnel: {
    starters: number;
    zero_solve_users: number;
    finishers: number;
    returners: number;
    all_time_starters: number;
    all_time_zero_solve_users: number;
    all_time_finishers: number;
    all_time_returners: number;
    /** YYYY-MM-DD of the first recorded Start press, or null before any. */
    entered_since: string | null;
  };
  solves: (string | number | null)[][];
  /**
   * Personalized Puzzles solved puzzles by source, `fetch_puzzle_difficulty`: [source (0 SR
   * item, 1 red herring, 2 retired lichess sharp filler, 3 similar player's blunder), solves,
   * good, inaccuracy, correct_guess]. Sources with no solves are absent.
   */
  puzzle_difficulty: number[][];
  /**
   * Blunder Check sessions per day, `fetch_blunder_check_sessions`: [day, sessions, users,
   * completed, abandoned, open, windows_composed].
   */
  blunder_check_sessions: (string | number | null)[][];
  /**
   * Blunder Check judged windows per day, `fetch_blunder_check_windows`: [day, windows, users,
   * points_scored, points_possible, cleared, caught, missed, false_alarm].
   */
  blunder_check_windows: (string | number | null)[][];
  /**
   * Blunder Check judged windows by type and ownership, `fetch_blunder_check_difficulty`:
   * [herring 0/1, own 0/1, windows, cleared, caught, missed, false_alarm]. Pairs with no
   * windows are absent.
   */
  blunder_check_difficulty: number[][];
  /**
   * Threat Check sessions per day, `fetch_threat_check_sessions`: the columns of
   * `blunder_check_sessions`.
   */
  threat_check_sessions: (string | number | null)[][];
  /**
   * Threat Check judged windows per day, `fetch_threat_check_windows`: [day, windows, users,
   * points_scored, points_possible, cleared, missed, wrong_arrow, false_alarm, timeout].
   */
  threat_check_windows: (string | number | null)[][];
  /**
   * Threat Check answered questions by verdict and ownership, `fetch_threat_check_difficulty`:
   * [verdict (0 none, 1 unclear, 2 threat), own 0/1, questions, correct, smaller_threat, missed,
   * wrong_arrow, false_alarm, timeout]. Pairs with no answers are absent.
   */
  threat_check_difficulty: number[][];
  /**
   * Sparring, app/services/activity_sparring.py, dated by the game's day; a server older than these
   * keys omits them. Games per day: [day, games, users, completed, abandoned, open, wins, draws].
   */
  sparring_sessions?: (string | number)[][];
  /** Players whose first game is in the range; `returned` of `eligible` played again on a later day. */
  sparring_return?: { players: number; completed_first: number; eligible: number; returned: number };
  /** Answers by day and question type: [day, type, count, full, part, points_scored, points_possible]. */
  sparring_checks?: (string | number)[][];
  /** Completed games by the belt their Score % is good for: [belt, from_score, games, wins, draws]. */
  sparring_game_scores?: (string | number)[][];
  /** Games with a check or the live feedback off: [switch, games, games_off, users_off]. */
  sparring_switches?: (string | number)[][];
  /** The "Disagree?" reports of Threat Check and Sparring, newest first; a server older than this key omits it. */
  disagree_reports?: DisagreeReportRow[];
  /** The user feedback, newest first; a server older than this key omits it. */
  feedback?: FeedbackRow[];
  imports: (string | number | null)[][];
  persona: (string | number | null)[][];
  bot_players: number;
  elo: number[][];
  funnel: (string | number | null)[][];
  stick: (string | number | null)[][];
  conversion: Record<string, number | string>;
  conversion_compare: (string | number | null)[][];
  purged_excluded: Record<string, number>;
}
