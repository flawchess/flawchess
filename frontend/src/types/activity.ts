/**
 * Mirrors the `Payload` TypedDict in `app/services/activity_queries.py` — the
 * full Activity Pulse dataset served by `GET /api/admin/activity/stats`.
 *
 * Row arrays are heterogeneous (a mix of dates, counts, and labels per row,
 * matching the raw SQL result shape), so they type as tuples of
 * `string | number | null` rather than a named interface per row — the same
 * shape pages/activity/render.js destructures positionally.
 */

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

export interface ActivityStatsPayload {
  generated_at: string;
  promoted_since: string;
  range: ActivitySelectedRange;
  data_start: string;
  days: string[];
  window_start_index: number;
  last_complete_index: number;
  activity: number[][];
  /**
   * Weekly user flow, `fetch_growth_accounting`: [week_end, is_guest 0/1, new, retained,
   * resurrected, churned]. Full 7-day weeks counted back from the last complete day, oldest
   * first, one row per audience per week.
   */
  growth: (string | number)[][];
  /**
   * Week-N retention by entry month, `fetch_cohort_retention`: [cohort 'YYYY-MM', is_guest 0/1,
   * week_n, eligible, active]. Weeks nobody is eligible for yet are absent.
   */
  cohort_retention: (string | number)[][];
  signups: (string | number | null)[][];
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
