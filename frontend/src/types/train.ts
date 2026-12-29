/**
 * TypeScript mirrors of the Train API Pydantic schemas
 * (app/schemas/train.py). Field-for-field, literal unions instead of bare
 * `string` per CLAUDE.md's type-safety rule.
 *
 * `TrainPuzzle` carries the server answer key (`key_move_uci`), the puzzle
 * type and the sharp runner-up so the phone grades against the key. They are
 * read only to start grading and are never displayed before the attempt. The
 * pre-attempt payload also carries the server-graded set
 * (`server_graded_moves`), read only after the move.
 * `last_move_uci` is the position's arrival, the prior half-move, never what
 * to play next.
 */

import type { TrainMoveTier } from '@/lib/trainScore';
import type { TrainPuzzleType } from '@/lib/trainArrows';
import type { BlunderTypeLine, GameInfo } from '@/types/blunderCheck';
import type { FacepalmType } from '@/types/library';

export interface TrainPuzzle {
  position: number;
  game_id: number | null;
  ply: number;
  fen: string;
  side_to_move: 'white' | 'black';
  last_move_uci: string | null;
  /**
   * The server-picked solution move. The think-time search evaluates the
   * position AFTER it, and the reveal names it. All three fields are OPTIONAL
   * on purpose: a stale server (or an old trainRevealCache entry) omits them,
   * and every consumer defaults with a single `?? null` (the
   * `SolveResponse.vetted_moves?` precedent). null means no usable key, which
   * keeps the legacy root-search grading.
   */
  key_move_uci?: string | null;
  /** The puzzle type, known before the attempt but never displayed until the reveal. */
  puzzle_type?: TrainPuzzleType | null;
  /** The sharp runner-up move, null for non-sharp puzzles; never displayed pre-attempt. */
  runner_up_uci?: string | null;
  /**
   * The moves whose grade the server owns, read only AFTER the move (never
   * displayed before the attempt). OPTIONAL because a stale server or an old
   * reveal-cache entry omits it; the one consumer defaults with a single
   * `?? []`. Empty for sharp fillers and the no-key path; includes the key for
   * soft and herring puzzles.
   */
  server_graded_moves?: ServerGradedMove[];
}

/** A move whose grade the server owns; read only after the move, never displayed pre-attempt. */
export interface ServerGradedMove {
  uci: string;
  tier: TrainMoveTier;
}

/**
 * One recorded solve's outcome, part of `TrainSessionResponse.solved_results`.
 *
 * One entry per `drill_solves` row with `solved_at IS NOT NULL`, in
 * `position` order. The client aggregates these with `scorePuzzle` +
 * `aggregateSessionScore` from `@/lib/trainScore` — that module stays the
 * single source of truth for scoring; this response
 * deliberately carries NO precomputed score integer.
 */
export interface SolvedResult {
  correct_guess: boolean;
  move_quality: TrainMoveTier;
  /**
   * The same three values `SolveResponse` already returned for this exact
   * position at the moment it was attempted — NOT a new answer-key leak
   * (mirrors this interface's own docstring rule above).
   * Entries here still carry no `position`, `game_id`, `ply` or best-move
   * field. `source` mirrors `SolveResponse.source` (required); `item_status`
   * and `due_date` mirror `SolveResponse.item_status`/`due_date` (nullable —
   * `null` for every non-SR source). `sharp_filler` is the retired lichess filler: it
   * only appears on solved results from before it was retired.
   */
  source: 'sr_item' | 'red_herring' | 'foreign_blunder' | 'sharp_filler';
  item_status: 'active' | 'mastered' | 'parked' | null;
  due_date: string | null;
}

/**
 * Response for POST /train/sessions — a composed or resumed session.
 *
 * `solved_results` is what makes "Scored today" correct on a device that
 * never saw the original solve responses — see `SolvedResult`'s docstring.
 * Empty for a freshly composed session and for the no-eligible-material
 * (`session_id === null`) case.
 *
 * `own_puzzle_count` is derived by the server per response and never persisted:
 * the number of the session's own-game puzzles (SR items, every position,
 * solved or not). 0 means the session holds no puzzle from the user's own games
 * (its puzzles are similarly rated players' blunders and herrings). The client
 * reads it only as `=== 0` (the intro welcome and the start-screen sentence).
 */
export interface TrainSessionResponse {
  session_id: number | null;
  session_date: string;
  expires_on: string;
  puzzle_count: number;
  requested_count: number;
  solved_count: number;
  blob_pending_count: number;
  puzzles: TrainPuzzle[];
  solved_results: SolvedResult[];
  own_puzzle_count: number;
}

/**
 * Response for GET /train/sessions/current, the Today landing's read (Phase 269). It never
 * composes: `session` is today's open or completed-in-window session, null when there is none
 * yet (Start composes it). `today` is the user's local day, the date the landing's daily host
 * persona is keyed on before a session exists.
 */
export interface CurrentSessionResponse {
  today: string;
  session: TrainSessionResponse | null;
}

/**
 * Body for POST /train/sessions/{session_id}/solve.
 *
 * The client asserts the three-way `move_quality` tier (grading happens
 * entirely client-side) but NEVER `correct_guess` — that is computed
 * server-side from the live blob classifier. The server derives the ladder
 * verdict as `move_quality != "wrong"`.
 */
export interface SolveRequest {
  position: number;
  guess: 'critical' | 'several';
  /** UCI move string: 4 chars normal ("e2e4"), 5 chars promotion ("e7e8q"). */
  played_move: string;
  move_quality: TrainMoveTier;
  /**
   * Think-time telemetry. Optional so a stale client bundle still solves;
   * never an input to grading or scoring.
   */
  telemetry?: SolveTelemetry;
  /**
   * The disagreement re-check record. Present exactly when a re-check
   * COMPLETED (confirmed or resolved); absent when none ran or it timed out or
   * errored, in which case the 1.5 s grade stands and the server credits
   * nothing. A client claim only: the server re-validates it.
   */
  recheck?: SolveRecheck;
  /**
   * The phone's 1.5 s grading reading, audit data only. Present for a keyed
   * solve graded on the phone, including played == key; absent on the legacy
   * no-key path, on a server-graded move's instant POST and when the after-key
   * search never completed. Frozen with the payload so a retry resends it
   * unchanged.
   */
  phone_grade?: PhoneGrade;
}

/**
 * Mirrors app/schemas/train.py PhoneGrade. ES values are mover-POV expected
 * scores in [0, 1] of the 1.5 s after-key and after-played searches; depths
 * are the engine depths reported with them (0 when no exact line arrived).
 * Audit data only, never a grading input. `v` is PHONE_GRADE_SCHEMA_VERSION
 * in lib/trainPhoneGrade.ts.
 */
export interface PhoneGrade {
  v: 1;
  tier: TrainMoveTier;
  key_es: number;
  played_es: number;
  key_depth: number;
  played_depth: number;
}

/** How a completed re-check ended: the 3 s reading still rates the played move good, or not. */
export type RecheckOutcome = 'confirmed' | 'resolved';

/**
 * Mirrors app/schemas/train.py SolveRecheck. ES values are mover-POV
 * expected scores in [0, 1]: `key_es`/`played_es` are the 1.5 s after-move
 * searches, `*_recheck` the 3 s ones. Depths are the engine depth reported
 * with each reading (0 when no exact line arrived). `v` is
 * RECHECK_SCHEMA_VERSION in lib/trainRecheck.ts.
 */
export interface SolveRecheck {
  v: 1;
  outcome: RecheckOutcome;
  key_es: number;
  played_es: number;
  key_es_recheck: number;
  played_es_recheck: number;
  key_depth: number;
  played_depth: number;
  key_depth_recheck: number;
  played_depth_recheck: number;
}

/** Device class sent with telemetry: a two-value class, never the raw UA string. */
export type TelemetryClient = 'mobile' | 'desktop';

/**
 * Mirrors app/schemas/train.py SolveTelemetry. Durations are integer
 * milliseconds of VISIBLE time; `v` is TELEMETRY_SCHEMA_VERSION.
 * `think_hidden_ms` is the think phase's hidden-tab time, kept distinct from
 * the review flush's `review_hidden_ms` because the server merges per key.
 */
export interface SolveTelemetry {
  v: 1;
  client?: TelemetryClient;
  guess_ms?: number;
  move_ms?: number;
  think_hidden_ms?: number;
  resumed?: boolean;
}

/**
 * Why a review flush was sent, closed set mirrored from
 * app/schemas/train.py with no third value. 'next' = the user pressed Next on
 * the reveal; 'pagehide' = the user left the reveal without pressing Next
 * (page hidden or unloaded, in-app route change or screen unmount, leaving
 * via Analyze). "Puzzle N was shown" is derived server-side from the previous
 * puzzle's `exit = 'next'`.
 */
export type ReviewExit = 'next' | 'pagehide';

/**
 * Mirrors app/schemas/train.py ReviewTelemetry. Every value is a CUMULATIVE
 * total for the reveal, because one reveal can be flushed several times
 * (non-Next exits, then Next) and the server merges per key, last write wins.
 * Durations are integer ms of VISIBLE time; hidden-tab time is
 * `review_hidden_ms`, distinct from the solve patch's `think_hidden_ms`.
 *
 * This client always sends v 2: chips selected / chips total / strip expanded
 * replace the v1 card keys, and `review_explored` means "forked at least one
 * sideline". v 1 is what older bundles still send; the server accepts both.
 */
export interface ReviewTelemetry {
  v: 2;
  exit: ReviewExit;
  review_ms?: number;
  review_hidden_ms?: number;
  /** Distinct chips selected beyond the default You chip. */
  review_chips_selected?: number;
  /** The most chips shown on this reveal. */
  review_chips_total?: number;
  /** The phone verdict strip was opened at least once. */
  review_strip_expanded?: boolean;
  review_line_steps?: number;
  review_explore_moves?: number;
  review_board_moves?: number;
  review_explored?: boolean;
  review_analyze_opened?: boolean;
  review_walkthrough?: boolean;
}

/**
 * Body of POST /train/sessions/{session_id}/solves/{position}/review. Mirrors
 * app/schemas/train.py ReviewRequest: the review telemetry keys plus the
 * optional late 1.5 s phone reading of a server-graded move, present only once
 * the background search settled. The server writes it once and never merges it
 * into telemetry.
 */
export interface ReviewRequest extends ReviewTelemetry {
  phone_grade?: PhoneGrade;
}

/**
 * One server-certified "also fine" alternative move — the wire mirror of
 * `app.schemas.train.VettedMove`. Structurally identical to
 * `trainArrows.ts`'s `TrainFineMove`, on purpose: the reveal overlay consumes
 * these entries directly. 'best' marks the deep best move itself, served first
 * on a soft puzzle alongside the certified second-best, so the "Also fine" row
 * always has a displayable entry after the overlay filters out the client's
 * own best/played arrows.
 */
export interface VettedMove {
  uci: string;
  quality: 'best' | 'good' | 'inaccuracy';
}

/**
 * Response for POST /train/sessions/{session_id}/solve.
 *
 * `correct_move` is the SR ladder's pass/fail verdict, also what the reveal's
 * check/cross mark reads. `move_quality` is the three-way scoring tier the
 * client's points formula consumes.
 *
 * `source` mirrors `puzzle_type` — it lands synchronously with this response,
 * so the your-game predicates in TrainReveal.tsx read `verdict.source`, never
 * the separate, asynchronously fetched `PuzzleRevealResponse.source` (which
 * would open a post-solve window where a real SR puzzle misrenders as
 * suppressed).
 */
export interface SolveResponse {
  correct_guess: boolean;
  correct_move: boolean;
  move_quality: TrainMoveTier;
  puzzle_type: 'sharp' | 'soft' | 'herring';
  source: 'sr_item' | 'red_herring' | 'foreign_blunder' | 'sharp_filler';
  item_status: 'active' | 'mastered' | 'parked' | null;
  streak: number | null;
  due_date: string | null;
  session_complete: boolean;
  /**
   * The server's certified "also fine" set and the graded-eval pair for a
   * key-move override (non-null exactly when the server overrode the client's
   * tier). All three fields are OPTIONAL on purpose: a `trainRevealCache`
   * entry written by an older bundle restores a `verdict` object with none of
   * these keys at runtime even though the compiler sees them — the same
   * graceful-degradation pattern `GradeResult.lines?` uses. Exactly one
   * nullish default per seam, at the consumption site.
   */
  vetted_moves?: VettedMove[];
  graded_es_before?: number | null;
  graded_es_after?: number | null;
  /**
   * True only when the server accepted a confirmed phone re-check, crediting
   * either guess. Optional for older trainRevealCache entries and a
   * not-yet-deployed server; read with a single `?? false`.
   */
  disagreement?: boolean;
}

/**
 * Response for GET /train/sessions/{session_id}/puzzles/{position}/reveal.
 * Reachable ONLY after the attempt is recorded (409 otherwise).
 *
 * Deliberately thin — NO `best_move`/`best_move_san`/`pv` fields. The best
 * move, the best line, and every eval shown in the reveal panel are computed
 * CLIENT-SIDE by the grading engine (`useTrainGradingEngine.ts`), never
 * derived or stored server-side (a server-stored Stockfish eval and the
 * client's own WASM search are not guaranteed to agree bit-for-bit). Do not
 * re-add these fields as a "fallback". The server picks the solution MOVE
 * (`TrainPuzzle.key_move_uci`); the phone still supplies every number.
 *
 * `played_in_game_move_uci` is the UCI counterpart of `played_in_game_san`,
 * behind the identical gate — used to dispatch the client's reveal-time engine
 * search.
 *
 * `game_id` is `number | null`: null for a foreign puzzle (never sent, D-21: the
 * game is a stranger's), and a red herring's source game can be nulled by
 * the OWNER deleting it (a global pool row survives independently) — never by
 * the solving user. A null `game_id` degrades the reveal's game footer to
 * nothing and hides the Analyze deep-link rather than disabling it.
 */
/** One visible tactic tag of a flaw: the motif name and its stored 0-based depth. Only sent
 * for a slot that passed the server's display gate (the analysis move strip's). */
export interface TacticSlot {
  motif: string;
  depth: number | null;
}

/**
 * The game move of a personalized puzzle as a flaw (Phase 264). `facepalm_score` (raw 0..1, the
 * library's live score) and `facepalm_type` make the line's "??" / "???" badge open the facepalm
 * popover; "???" is `isFacepalmBlunder(facepalm_score)` (264 D-23). Both null for a mistake or
 * an unscored blunder. `type_line` and the two tag slots feed the rest of the avatar's line
 * (lib/gameBlunderSentence.ts).
 */
export interface GameMoveFlaw {
  facepalm_score: number | null;
  facepalm_type: FacepalmType | null;
  type_line: BlunderTypeLine | null;
  allowed_tactic: TacticSlot | null;
  missed_tactic: TacticSlot | null;
}

export interface PuzzleRevealResponse {
  game_id: number | null;
  ply: number;
  fen: string;
  played_in_game_san: string | null;
  played_in_game_move_uci: string | null;
  puzzle_type: 'sharp' | 'soft' | 'herring';
  source: 'sr_item' | 'red_herring' | 'foreign_blunder' | 'sharp_filler';
  has_tactic_lines: boolean;
  /**
   * The game move as a flaw (Phase 264); null for a herring, whose game move is good.
   * OPTIONAL: a stale server or an old reveal-cache entry omits it.
   */
  flaw?: GameMoveFlaw | null;
  /**
   * Neutral facts of a stranger's game for a foreign puzzle only (D-21): time control, the
   * mover's rating, date; no usernames or ids. Optional because a pre-deploy server omits it.
   */
  game_info?: GameInfo | null;
}

/** Finished reveal-tour parts, 0..3; 3 means the whole tour is done. */
export type RevealTourStage = 0 | 1 | 2 | 3;

/** Response for GET /train/settings.
 *
 * The backend CHECK bound on `reminder_hour` is 0..23 inclusive
 * (`REMINDER_HOUR_MIN`/`REMINDER_HOUR_MAX` in `app/services/train_scheduler.py`).
 *
 * `reminder_intent_at` is an ISO instant string, or null if the user has never
 * expressed install intent.
 */
export interface TrainSettingsResponse {
  timezone: string;
  weekday_mask: number;
  puzzles_per_session: number;
  reminder_enabled: boolean;
  reminder_hour: number;
  reminder_intent_at: string | null;
  /**
   * Server-stamped, read-only "seen" watermarks for the intro and
   * score-explanation steppers (`intro_seen_at`, `sr_explained_at`), stamped
   * by `POST /train/onboarding/{step}` only on a COMPLETED stepper (an
   * abandoned one replays). The first-reveal tour is a forward-only count of
   * finished parts instead, `reveal_tour_stage` (0 = none, 3 = whole tour
   * done). None of these is writable via `TrainSettingsUpdate`: a PUT body can
   * never smuggle a server-owned field, same rule as `reminder_last_sent_on`.
   */
  intro_seen_at: string | null;
  reveal_tour_stage: RevealTourStage;
  sr_explained_at: string | null;
  /**
   * Whether ANY of the account's push subscriptions
   * came from a mobile browser (server-side User-Agent check). Account-wide,
   * unlike the per-device subscription probe — the desktop score screen uses
   * it to swap the phone QR handoff for a "reminders on your phone" line.
   */
  has_mobile_subscription: boolean;
  /** Blunder-check sequences per session; 0 turns the mode off (Phase 251). */
  blunder_check_per_session: number;
  /** The self-declared level, or null until asked (only needed for a user with no rated games). */
  blunder_check_level: BlunderCheckLevel | null;
  /** Threat Check sequences per session, 0 to 18 in steps of 3; 0 turns the mode off (Phase 282). */
  threat_check_per_session: number;
  /** Sparring games a day, 0 to 3: the daily goal and the limit; 0 turns the mode off (Phase 288). */
  sparring_games_per_day: number;
}

/** The self-declared blunder-check level (D-17). Mirrors the backend `BlunderCheckLevel`. */
export type BlunderCheckLevel = 'beginner' | 'intermediate' | 'advanced';

/** Body for PUT /train/settings — a separate shape so a PUT can never smuggle
 * a server-owned field (mirrors the backend's `TrainSettingsUpdate`).
 *
 * This is a full-replace body with exactly one call site
 * (`useTrainSettings.ts`'s `mutationFn`) — every field here must be sent on
 * every save, or an existing save 422s the moment the backend requires it.
 * `reminder_intent_at` is required-but-nullable — an ISO instant
 * string or null, never omitted. */
export interface TrainSettingsUpdate {
  timezone: string;
  weekday_mask: number;
  puzzles_per_session: number;
  reminder_enabled: boolean;
  reminder_hour: number;
  reminder_intent_at: string | null;
  /** Optional: omitted keeps the stored value (the one exception to the full-replace body). */
  blunder_check_per_session?: number;
  blunder_check_level?: BlunderCheckLevel | null;
  /** Optional like the blunder-check size: omitted keeps the stored value (Phase 282). */
  threat_check_per_session?: number;
  /** Optional too: omitted keeps the stored value (Phase 288). */
  sparring_games_per_day?: number;
}

/**
 * The server-computed empty-state discriminant (mirrors the
 * backend `_pool_state`). `'no_material'` = never had any qualifying
 * material (cold start); `'exhausted'` = material existed but nothing is
 * waiting and nothing is still analyzing; `'available'` = every other case,
 * including a zero-`drill_items` user whose blunders are still being
 * analyzed ("catching up", not a cold start). The client performs no
 * arithmetic to pick between the two empty states — this field is the
 * single source of truth.
 */
export type TrainPoolState = 'no_material' | 'exhausted' | 'available';

/** One Train mode's state on the Today card. Mirrors the backend `TrainModeState`. */
export type TrainModeState = 'pending' | 'in_progress' | 'done' | 'off';

/** One Train mode's row (`remaining` is what is left in the session; `pending` feeds the nav badge). */
export interface TrainModeProgress {
  size: number;
  state: TrainModeState;
  remaining: number;
  pending: number;
  first_session_done: boolean;
}

/** The blunder-check row: the common fields plus today's points and the level step (D-17, D-20). */
export interface TrainBlunderCheckModeProgress extends TrainModeProgress {
  points_today: number;
  has_rated_games: boolean;
  needs_level: boolean;
}

/** The Threat Check row (Phase 282): the common fields plus today's points. */
export interface TrainThreatCheckModeProgress extends TrainModeProgress {
  points_today: number;
}

/**
 * The Sparring row (Phase 288): `size` is games a day, the goal and the limit. `state` is `done`
 * once the day's goal was reached, also when it is raised afterwards: `slots_used` below `size`
 * then means another game can be played.
 */
export interface TrainSparringModeProgress extends TrainModeProgress {
  points_today: number;
  /** Games of the day that count to the goal. */
  games_counted: number;
  /** Slots used today, one per started game. One resigned too early gives it back when the goal is raised. */
  slots_used: number;
}

/** The four Train modes' rows. */
export interface TrainModesProgress {
  puzzles: TrainModeProgress;
  blunder_check: TrainBlunderCheckModeProgress;
  threat_check: TrainThreatCheckModeProgress;
  sparring: TrainSparringModeProgress;
}

/** The Train modes, in page order (the order of the cards and of the score screens' hand-off). */
export type TrainModeKey = keyof TrainModesProgress;

/**
 * Response for GET /train/progress.
 *
 * `session_streak_count` and `shield_level` (a plain 0-7 number) mirror the
 * persisted per-scheduled-day tick snapshot on `train_settings`; the returned
 * values are always exactly what is persisted. `current_week_required` is
 * null when `weekday_mask === 0` ("train anytime" has no denominator to
 * show). `mastered_count`/`parked_count` are computed on the fly from
 * `drill_items` (unaffected by the tick snapshot).
 *
 * `waiting_count` is the open session's unsolved remainder, 0 once today's
 * session is done, else the full session size Start would compose (Phase 269
 * D-03; a rare overcount when foreign blunders run short). `next_due_date`
 * is the earliest date an ACTIVE item will next resurface, or null when
 * nothing will (the "All caught up!" empty state's date).
 *
 * `streak_reset_notice` is derived from the
 * RESULTING state (never from "did this call settle the reset"), so it
 * survives a page reload.
 *
 * `badge_visible` is a DISPLAY HINT ONLY — it gates no server-side
 * authorization, and the number the nav badge shows still comes
 * from `waiting_count`. The client MUST NEVER attempt its own day-of-week or
 * timezone math here — it has no `weekday_mask` and no clean way to
 * reproduce the backend's `local_today` — this field is the single source
 * of truth for whether the badge should show.
 */
export interface TrainProgressResponse {
  /** Per-mode rows the Today card renders (Phase 251). */
  modes: TrainModesProgress;
  /** True once one finished mode has completed the day (282 D-30). On an unscheduled day: the last
   * scheduled one. */
  day_complete: boolean;
  /** Sum of the modes' badge counts (251 D-13, 282 D-20). */
  pending_count: number;
  /** True while the one-time blunder-check launch notice shows (D-21). */
  blunder_check_notice: boolean;
  /** True while the one-time Threat Check launch notice shows (Phase 282 D-19). */
  threat_check_notice: boolean;
  /** True while the one-time Sparring launch notice shows (Phase 288). */
  sparring_notice: boolean;
  session_streak_count: number;
  shield_level: number;
  current_week_completed: number;
  current_week_required: number | null;
  streak_reset_notice: boolean;
  mastered_count: number;
  parked_count: number;
  waiting_count: number;
  pool_state: TrainPoolState;
  next_due_date: string | null;
  badge_visible: boolean;
}

// ─── Weekly leaderboards ─────────────────────────────────────────

/**
 * Which weekly board a payload or tab refers to. Mirrors app/schemas/train.py.
 * The values double as the keys of TrainLeaderboardResponse.
 */
export type LeaderboardBoardKind =
  | 'points'
  | 'accuracy'
  | 'blunder_check_points'
  | 'blunder_check_score'
  | 'threat_check_points'
  | 'threat_check_score'
  | 'sparring_points'
  | 'sparring_score';

/**
 * Row visibility. `'public'` for every row except the viewer's own private
 * would-be row: `'hidden'` (opted out) or `'guest'` (ghost row).
 * Mirrors app/schemas/train.py.
 */
export type LeaderboardVisibility = 'public' | 'hidden' | 'guest';

/** Medal types, best first. Mirrors app/schemas/train.py. */
export type MedalKind = 'gold' | 'silver' | 'bronze';

/** Lifetime medal counts of one row's user. Mirrors app/schemas/train.py. */
export interface LeaderboardMedals {
  gold: number;
  silver: number;
  bronze: number;
}

/** One medal on last week's podium. Mirrors app/schemas/train.py. */
export interface LeaderboardPodiumEntry {
  medal: MedalKind;
  /** Read-time masked by the server ("Anonymous" / "Deleted user"); render as text only. */
  name: string;
  /** True only on the viewer's own entry; carries no user id. */
  is_viewer: boolean;
}

/** Last week's podium plus the viewer's own non-medal rank. Mirrors app/schemas/train.py. */
export interface LeaderboardLastWeek {
  /** ISO date of the previous Monday (UTC). */
  week_start: string;
  /** Server-ordered gold to bronze, every tied name listed; empty means no podium line. */
  podium: LeaderboardPodiumEntry[];
  /** Set only for the viewer's own row that earned no medal. */
  viewer_final_rank: number | null;
}

/** One ranked row of a weekly board. Mirrors app/schemas/train.py. */
export interface LeaderboardRow {
  /**
   * Null marks a tentative Accuracy entry: listed below every qualified row,
   * without a rank.
   */
  rank: number | null;
  name: string;
  /** Points, or the floored accuracy percent. */
  value: number;
  /**
   * All solves (points board) or non-filler solves (accuracy board). On the
   * blunder-check boards: the number of ended sequences (windows) this week.
   */
  puzzles: number;
  /** Accuracy board only: fewer than 20 qualifying puzzles this week. */
  tentative: boolean;
  is_viewer: boolean;
  visibility: LeaderboardVisibility;
  /** True when a gap marker belongs before this row. */
  gap_before: boolean;
  /** True on the last shown row when ranks below it are cut: a gap marker follows it. */
  gap_after: boolean;
  /** Lifetime medals of this row's owner on this board; all zero when none. */
  medals: LeaderboardMedals;
}

/** The viewer's own standing on one board. Mirrors app/schemas/train.py. */
export interface LeaderboardViewer {
  /** Null while the viewer is a tentative Accuracy entry. */
  rank: number | null;
  /**
   * Rank without the given session's solves (score screen only), else null.
   * Also null when the viewer is tentative with or without the session.
   */
  rank_without_session: number | null;
  tentative: boolean;
  /** Puzzles still needed to qualify; on the blunder-check Score % board, sequences (windows). */
  puzzles_to_qualify: number;
  visibility: LeaderboardVisibility;
}

/** One board: rows, the viewer's standing and last week's result. */
export interface LeaderboardBoard {
  rows: LeaderboardRow[];
  viewer: LeaderboardViewer | null;
  /** Previous ISO week only; null means there is nothing to show. */
  last_week: LeaderboardLastWeek | null;
}

/** Response for GET /train/leaderboard. Mirrors app/schemas/train.py. */
export interface TrainLeaderboardResponse {
  week_start: string;
  week_end: string;
  /** Server-computed remainder to week_end; the client never does its own week math. */
  seconds_remaining: number;
  points: LeaderboardBoard;
  accuracy: LeaderboardBoard;
  /** Blunder-check points; `puzzles` on its rows is the sequence (window) count. */
  blunder_check_points: LeaderboardBoard;
  /**
   * Blunder-check Score %: tentative (rank null) below 18 sequences. `puzzles` on
   * its rows is the sequence count; `rank_without_session` is always null here.
   */
  blunder_check_score: LeaderboardBoard;
  /** Threat Check points (Phase 282); `puzzles` on its rows is the sequence (window) count. */
  threat_check_points: LeaderboardBoard;
  /** Threat Check Score %: tentative (rank null) below 18 sequences, as blunder check. */
  threat_check_score: LeaderboardBoard;
  /** Sparring points (Phase 288); `puzzles` on its rows is the game count. */
  sparring_points: LeaderboardBoard;
  /** Sparring Score %: only games with all three checks on; tentative (rank null) below 3 games. */
  sparring_score: LeaderboardBoard;
}

// ─── Medal claim ─────────────────────────────────────────────────

/** One unclaimed medal awaiting the claim dialog. Mirrors app/schemas/train.py. */
export interface UnclaimedMedal {
  /** ISO date of the week's Monday (UTC); render with parseISO, never `new Date`. */
  week_start: string;
  board: LeaderboardBoardKind;
  medal: MedalKind;
  /** Final points, or the floored accuracy percent. */
  value: number;
  /** Another user holds the same medal on the same week and board. */
  shared: boolean;
}

/** Response for GET /train/medals/unclaimed: newest week first, then points, accuracy, blunder-check points, blunder-check score. */
export interface UnclaimedMedalsResponse {
  medals: UnclaimedMedal[];
}

/** Natural per-user key of a medal, the body item of POST /train/medals/claim. Mirrors app/schemas/train.py. */
export interface MedalKey {
  week_start: string;
  board: LeaderboardBoardKind;
}

// ─── Archive ─────────────────────────────────────────────────────

/** Which archive list a puzzle lives in. Mirrors the status filter of GET /train/archive. */
export type ArchiveList = 'mastered' | 'parked';

export type ArchiveSeverity = 'mistake' | 'blunder';

/**
 * One archived (mastered or parked) puzzle. Mirrors app/schemas/train.py field for
 * field. Carries the board of the Flaw card (Phase 279): archived puzzles never come
 * back to be solved, so the best move and the tactics are no secret here.
 */
export interface TrainArchiveItem {
  game_id: number;
  ply: number;
  /** The full FEN after the played move; null only for an unreplayable PGN. */
  fen_after: string | null;
  /** The move the user originally played; null for an unreplayable PGN. */
  played_move_uci: string | null;
  played_move_san: string | null;
  /** The engine's best move from the position before the played move (UCI). */
  best_move: string | null;
  /** The opponent's best reply to the played move (UCI). */
  reply_move: string | null;
  /** Tactic slots after the display gate; the depth is the stored 0-based one. */
  allowed_tactic_motif: string | null;
  allowed_tactic_depth: number | null;
  missed_tactic_motif: string | null;
  missed_tactic_depth: number | null;
  /** null for an evicted puzzle, no longer classified as a mistake. */
  severity: ArchiveSeverity | null;
  /**
   * The Flaw card's "???" inputs: raw 0..1 library facepalm score, its type and the type line.
   * Null for a mistake, an evicted puzzle and an unscored blunder.
   */
  facepalm_score: number | null;
  facepalm_type: FacepalmType | null;
  type_line: BlunderTypeLine | null;
  user_color: 'white' | 'black';
  last_solved_at: string | null;
  fail_count: number;
  white_username: string | null;
  black_username: string | null;
  white_rating: number | null;
  black_rating: number | null;
  played_at: string | null;
  time_control_bucket: 'bullet' | 'blitz' | 'rapid' | 'classical' | null;
  time_control_str: string | null;
}

/** GET /train/archive: one page of items plus the list's full size. Mirrors app/schemas/train.py. */
export interface TrainArchiveResponse {
  items: TrainArchiveItem[];
  total: number;
}
