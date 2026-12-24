/**
 * Shared GET /train/progress fixture pieces for the Train tests (Phase 251): the per-mode rows
 * and the plan 06 fields every `TrainProgressResponse` fixture now carries.
 */
import type {
  TrainBlunderCheckModeProgress,
  TrainModeProgress,
  TrainProgressResponse,
  TrainSparringModeProgress,
  TrainThreatCheckModeProgress,
} from '@/types/train';

const PUZZLES_PER_SESSION = 6;
const BLUNDER_CHECK_PER_SESSION = 6;
const THREAT_CHECK_PER_SESSION = 3;

export const PUZZLES_MODE: TrainModeProgress = {
  size: PUZZLES_PER_SESSION,
  state: 'pending',
  remaining: 0,
  pending: 0,
  first_session_done: false,
};

export const BLUNDER_CHECK_MODE: TrainBlunderCheckModeProgress = {
  size: BLUNDER_CHECK_PER_SESSION,
  state: 'pending',
  remaining: BLUNDER_CHECK_PER_SESSION,
  pending: BLUNDER_CHECK_PER_SESSION,
  first_session_done: false,
  points_today: 0,
  has_rated_games: true,
  needs_level: false,
};

/** Threat Check switched off (Phase 282): the default in the shared fixture, so the tests of
 * the two older modes keep describing a two-mode day. */
export const THREAT_CHECK_MODE_OFF: TrainThreatCheckModeProgress = {
  size: 0,
  state: 'off',
  remaining: 0,
  pending: 0,
  first_session_done: false,
  points_today: 0,
};

/** Threat Check owed today at its default size (Phase 282). */
export const THREAT_CHECK_MODE: TrainThreatCheckModeProgress = {
  size: THREAT_CHECK_PER_SESSION,
  state: 'pending',
  remaining: THREAT_CHECK_PER_SESSION,
  pending: THREAT_CHECK_PER_SESSION,
  first_session_done: false,
  points_today: 0,
};

/** Sparring switched off (Phase 288): the default in the shared fixture, as for Threat Check. */
export const SPARRING_MODE_OFF: TrainSparringModeProgress = {
  size: 0,
  state: 'off',
  remaining: 0,
  pending: 0,
  first_session_done: false,
  points_today: 0,
  games_counted: 0,
  games_started: 0,
};

/** One Sparring game owed today, the default goal (Phase 288). */
export const SPARRING_MODE: TrainSparringModeProgress = {
  ...SPARRING_MODE_OFF,
  size: 1,
  state: 'pending',
  remaining: 1,
  pending: 1,
};

/** The per-mode `TrainProgressResponse` fields (plan 06 of Phase 251, Phase 282), spread into
 * a fixture. */
export const PHASE_251_PROGRESS_FIELDS: Pick<
  TrainProgressResponse,
  | 'modes'
  | 'day_complete'
  | 'pending_count'
  | 'blunder_check_notice'
  | 'threat_check_notice'
  | 'sparring_notice'
> = {
  modes: {
    puzzles: PUZZLES_MODE,
    blunder_check: BLUNDER_CHECK_MODE,
    threat_check: THREAT_CHECK_MODE_OFF,
    sparring: SPARRING_MODE_OFF,
  },
  day_complete: false,
  pending_count: PUZZLES_MODE.pending + BLUNDER_CHECK_MODE.pending,
  blunder_check_notice: false,
  threat_check_notice: false,
  sparring_notice: false,
};
