import axios from 'axios';
import * as Sentry from '@sentry/react';
import { queryClient } from '@/lib/queryClient';
import { isGatewayStatus, reportGatewayError } from '@/lib/apiOutage';
import {
  DEV_CLOCK_ENABLED,
  DEV_CLOCK_OFFSET_HEADER,
  readDevClockOffsetMinutes,
} from '@/lib/devClock';
import { stashReturnTo } from '@/lib/returnTo';
import { ADMIN_RETURN_TOKEN_STORAGE_KEY } from '@/lib/impersonation';
import type {
  PositionBookmarkResponse, PositionBookmarkCreate, PositionBookmarkUpdate,
  PositionBookmarkReorderRequest, TimeSeriesRequest, TimeSeriesResponse,
  MatchSideUpdateRequest
} from '@/types/position_bookmarks';
import type {
  RatingHistoryResponse,
  GlobalStatsResponse,
  MostPlayedOpeningsResponse,
  BookmarkPhaseEntryRequest,
  BookmarkPhaseEntryResponse,
} from '@/types/stats';
import type { OutOfOpeningStatsResponse } from '@/types/openingOut';
import type { EndgameGamesResponse, EndgameRankedStatsResponse, EndgameStatsResponse } from '@/types/endgames';
import type { FacepalmScoreRequest, FacepalmScoreResponse } from '@/lib/liveFacepalm';
import { toListPlies } from '@/lib/gamePlies';
import type { FlawSeverityFilter, GameFlawCard, LibraryGamesResponse, FlawStatsResponse, LibraryFlawsResponse, FlawComparisonResponse, FacepalmComparisonResponse, TacticComparisonResponse, TacticLinesResponse } from '@/types/library';
import type { OpponentStrengthRange } from '@/types/api';
import { rangeToQueryParams } from '@/lib/opponentStrength';
import type { DisagreeReportData } from '@/types/disagreeReport';
import type { FeedbackRequest, FeedbackResponse } from '@/types/feedback';
import type { StoreBotGameRequest, StoreBotGameResponse, PersonaWinsResponse } from '@/types/bots';
import type {
  CurrentSessionResponse,
  TrainSessionResponse,
  SolveRequest,
  SolveResponse,
  PuzzleRevealResponse,
  TrainSettingsResponse,
  TrainSettingsUpdate,
  TrainProgressResponse,
  TrainLeaderboardResponse,
  TrainArchiveResponse,
  ArchiveList,
  UnclaimedMedalsResponse,
  MedalKey,
  ReviewRequest,
} from '@/types/train';
import type { OnboardingStep } from '@/hooks/useTrainOnboarding';
import type {
  AnswerRequest,
  AnswerResponse,
  BetterMoveRequest,
  BetterMoveResponse,
  BlunderCheckSessionResponse,
  SessionResultResponse,
  WindowSolution,
  WindowStartResponse,
} from '@/types/blunderCheck';
import type {
  ThreatAnswerRequest,
  ThreatAnswerResponse,
  PositionThreatsResponse,
  ThreatCheckSessionResponse,
  ThreatReportRequest,
  ThreatSessionResult,
  ThreatWindowSolution,
  ThreatWindowStartResponse,
} from '@/types/threatCheck';
import type {
  SparringAnswerRequest,
  SparringBeltKey,
  SparringBeltsResponse,
  SparringGameResponse,
  SparringMoveRequest,
  SparringSummaryResponse,
  SparringReviewResponse,
  SparringTurnRequest,
  SparringTurnResponse,
  StartSparringRequest,
} from '@/types/sparring';
import type {
  DevTriggerReminderResponse,
  PushSubscribeRequest,
  PushSubscribeResponse,
  VapidPublicKeyResponse,
} from '@/types/push';

const API_BASE_URL = '/api';
const AUTH_TOKEN_STORAGE_KEY = 'auth_token';
/** First HTTP status that is a server bug (reported to Sentry by the keepalive flush). */
const SERVER_ERROR_MIN_STATUS = 500;

/**
 * Central Axios instance.
 *
 * Uses relative URLs so the Vite dev-server proxy forwards requests to the
 * FastAPI backend at http://localhost:8000.  In production the same relative
 * paths work because the frontend is served from the same origin as the API.
 */
export const apiClient = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
  // FastAPI expects repeated keys for array params (e.g. time_control=blitz&time_control=rapid),
  // not bracket notation (time_control[]=blitz) which is axios's default.
  // Bug fix: without this, array query params like time_control and platform were silently
  // ignored by the backend, causing filters to have no effect on GET endpoints.
  paramsSerializer: {
    indexes: null,
  },
});

// ─── Request interceptor: attach Bearer token (+ dev clock offset) ────────

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  // Dev-only simulated clock for testing Train's day/week schedule without
  // waiting real days (see lib/devClock.ts). DEV_CLOCK_ENABLED is a
  // compile-time constant, so this whole branch is dropped from prod builds —
  // and the backend ignores the header outside ENVIRONMENT=development anyway.
  if (DEV_CLOCK_ENABLED) {
    const offsetMinutes = readDevClockOffsetMinutes();
    if (offsetMinutes !== 0) {
      config.headers[DEV_CLOCK_OFFSET_HEADER] = String(offsetMinutes);
    }
  }
  return config;
});

// ─── Response interceptor: handle 401, watch for an API outage ───────────

apiClient.interceptors.response.use(
  (response) => response,
  (error: unknown) => {
    if (axios.isAxiosError(error) && isGatewayStatus(error.response?.status ?? 0)) {
      reportGatewayError();
    }
    if (
      axios.isAxiosError(error) &&
      error.response?.status === 401
    ) {
      const onLoginPage = window.location.pathname === '/login';
      // config.url is relative to baseURL ('/api'), so auth routes start with
      // '/auth/'. The old '/api/auth/' prefix never matched, so a saved guest
      // token that 401'd on /auth/guest/refresh hard-redirected to /login instead
      // of falling through to a fresh guest in loginAsGuest.
      const isAuthRoute = (error.config?.url ?? '').startsWith('/auth/');
      // Only a request that carried a token can mean "session expired".
      // ProtectedLayout's profile query fires before its no-token redirect to the
      // home page; a tokenless 401 must not hard-redirect a signed-out visitor to
      // /login, which would override the home-page landing.
      const sentToken = error.config?.headers?.Authorization != null;

      if (!onLoginPage && !isAuthRoute && sentToken) {
        queryClient.clear();
        localStorage.removeItem('auth_token');
        // An expired impersonation session must not leave the superuser's 7-day JWT
        // behind in storage with no visible session.
        localStorage.removeItem(ADMIN_RETURN_TOKEN_STORAGE_KEY);
        // An expired session (e.g. a Train reminder push to /train) returns to
        // the page after re-login instead of the default landing.
        stashReturnTo(window.location.pathname + window.location.search);
        window.location.href = '/login';
      }
    }
    return Promise.reject(error);
  },
);

// ─── Filter Params Builder ────────────────────────────────────────────────────

/** Build query params object from standard filter parameters, omitting empty/default values. */
export function buildFilterParams(params: {
  time_control?: string[] | null;
  platform?: string[] | null;
  from_date?: string | null;
  to_date?: string | null;
  rated?: boolean | null;
  opponent_strength?: OpponentStrengthRange;
  window?: number;
  color?: string | null;
  // Library-only "Pasted" opt-in. Omitted when false/absent so a default
  // (unfiltered) call sends nothing, matching the has_gem/has_great
  // conditional-inclusion pattern in libraryApi.getGames.
  include_pasted?: boolean;
}): Record<string, string | string[] | number | boolean> {
  const result: Record<string, string | string[] | number | boolean> = {};
  if (params.time_control) result.time_control = params.time_control;
  if (params.platform) result.platform = params.platform;
  if (params.from_date) result.from_date = params.from_date;
  if (params.to_date) result.to_date = params.to_date;
  if (params.rated !== null && params.rated !== undefined) result.rated = params.rated;
  if (params.opponent_strength) {
    const gap = rangeToQueryParams(params.opponent_strength);
    if (gap.opponent_gap_min !== undefined) result.opponent_gap_min = gap.opponent_gap_min;
    if (gap.opponent_gap_max !== undefined) result.opponent_gap_max = gap.opponent_gap_max;
  }
  if (params.window) result.window = params.window;
  if (params.color) result.color = params.color;
  if (params.include_pasted) result.include_pasted = true;
  return result;
}

// ─── Position Bookmarks API ───────────────────────────────────────────────────

export const positionBookmarksApi = {
  list: () =>
    apiClient.get<PositionBookmarkResponse[]>('/position-bookmarks').then(r => r.data),
  create: (data: PositionBookmarkCreate) =>
    apiClient.post<PositionBookmarkResponse>('/position-bookmarks', data).then(r => r.data),
  updateLabel: (id: number, data: PositionBookmarkUpdate) =>
    apiClient.put<PositionBookmarkResponse>(`/position-bookmarks/${id}`, data).then(r => r.data),
  remove: (id: number) =>
    apiClient.delete(`/position-bookmarks/${id}`),
  reorder: (req: PositionBookmarkReorderRequest) =>
    apiClient.put<PositionBookmarkResponse[]>('/position-bookmarks/reorder', req).then(r => r.data),
  updateMatchSide: (id: number, data: MatchSideUpdateRequest) =>
    apiClient.patch<PositionBookmarkResponse>(`/position-bookmarks/${id}/match-side`, data).then(r => r.data),
};

// ─── Time Series API ──────────────────────────────────────────────────────────

export const timeSeriesApi = {
  fetch: (req: TimeSeriesRequest) =>
    apiClient.post<TimeSeriesResponse>('/openings/time-series', req).then(r => r.data),
};

// ─── Openings API ─────────────────────────────────────────────────────────────

export const openingsApi = {
  // Takes no filters on purpose: the out-of-the-opening ranking is filter-independent
  // (canonical ranked slice only, D-12), so the sidebar filters must not reach it.
  getOutOfOpeningStats: () =>
    apiClient.get<OutOfOpeningStatsResponse>('/openings/out-of-opening-stats').then(r => r.data),
};

// ─── Stats API ────────────────────────────────────────────────────────────────

export const statsApi = {
  getRatingHistory: (
    dateParams: { from_date?: string; to_date?: string },
    platform: string | null,
    opponentStrength: OpponentStrengthRange,
  ) =>
    apiClient.get<RatingHistoryResponse>('/stats/rating-history', {
      params: buildFilterParams({
        ...dateParams,
        platform: platform ? [platform] : null,
        opponent_strength: opponentStrength,
      }),
    }).then(r => r.data),

  getGlobalStats: (
    dateParams: { from_date?: string; to_date?: string },
    platform: string | null,
    opponentStrength: OpponentStrengthRange,
    color: string | null = null,
  ) =>
    apiClient.get<GlobalStatsResponse>('/stats/global', {
      params: buildFilterParams({
        ...dateParams,
        platform: platform ? [platform] : null,
        opponent_strength: opponentStrength,
        color,
      }),
    }).then(r => r.data),

  getMostPlayedOpenings: (params?: {
    from_date?: string | null;
    to_date?: string | null;
    time_control?: string[] | null;
    platform?: string[] | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
  }) =>
    apiClient.get<MostPlayedOpeningsResponse>('/stats/most-played-openings', {
      params: buildFilterParams(params ?? {}),
    }).then(r => r.data),

  getBookmarkPhaseEntryMetrics: (req: BookmarkPhaseEntryRequest) =>
    apiClient.post<BookmarkPhaseEntryResponse>('/stats/bookmark-phase-entry-metrics', req).then(r => r.data),
};

// ─── Endgame Analytics API ────────────────────────────────────────────────────

// No color parameter passed: endgame stats are color-agnostic.
export const endgameApi = {
  // The Games tab's filtered per-category stats (and its
  // "N of M games with an endgame matched" total). Honours every sidebar filter.
  getStats: (params: {
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
  }) =>
    apiClient.get<EndgameStatsResponse>('/endgames/stats', {
      params: buildFilterParams(params),
    }).then(r => r.data),

  // Ranked-sample stats per time control. Takes no filters:
  // the Stats tab ignores the shared filter state entirely.
  getRankedStats: () =>
    apiClient.get<EndgameRankedStatsResponse>('/endgames/ranked-stats').then(r => r.data),

  getGames: (params: {
    endgame_class: string;
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
    offset?: number;
    limit?: number;
  }) =>
    apiClient.get<EndgameGamesResponse>('/endgames/games', {
      params: {
        endgame_class: params.endgame_class,
        ...buildFilterParams(params),
        offset: params.offset ?? 0,
        limit: params.limit ?? 20,
      },
    }).then(r => r.data),
};

// ─── Feedback API ─────────────────────────────────────────────────────────────

export const feedbackApi = {
  submit: (data: FeedbackRequest) =>
    apiClient.post<FeedbackResponse>('/feedback', data).then(r => r.data),
};

// ─── Bots API ─────────────────────────────────────────────────────────────────

export const botsApi = {
  storeGame: (data: StoreBotGameRequest) =>
    apiClient.post<StoreBotGameResponse>('/bots/games', data).then(r => r.data),
  getPersonaWins: () =>
    apiClient.get<PersonaWinsResponse>('/bots/persona-wins').then(r => r.data),
};

// ─── Train API ────────────────────────────────────────────────────────────────

export const trainApi = {
  /** The landing's read of today's session; never composes (Phase 269). */
  getCurrentSession: () =>
    apiClient.get<CurrentSessionResponse>('/train/sessions/current').then(r => r.data),
  /** Start/Resume: resumes the open session or composes one, and stamps it entered. */
  composeOrResumeSession: () =>
    apiClient.post<TrainSessionResponse>('/train/sessions').then(r => r.data),
  solvePuzzle: (sessionId: number, data: SolveRequest) =>
    apiClient.post<SolveResponse>(`/train/sessions/${sessionId}/solve`, data).then(r => r.data),
  revealPuzzle: (sessionId: number, position: number) =>
    apiClient
      .get<PuzzleRevealResponse>(`/train/sessions/${sessionId}/puzzles/${position}/reveal`)
      .then(r => r.data),
  getSettings: () =>
    apiClient.get<TrainSettingsResponse>('/train/settings').then(r => r.data),
  updateSettings: (data: TrainSettingsUpdate) =>
    apiClient.put<TrainSettingsResponse>('/train/settings', data).then(r => r.data),
  getProgress: () =>
    apiClient.get<TrainProgressResponse>('/train/progress').then(r => r.data),
  /** Dismisses the blunder-check launch notice on the streak card (204, idempotent, caller-scoped). */
  dismissBlunderCheckNotice: () =>
    apiClient.post<void>('/train/blunder-check-notice/dismiss').then(() => undefined),
  /** Dismisses the Threat Check launch notice (204, idempotent, caller-scoped; Phase 282). */
  dismissThreatCheckNotice: () =>
    apiClient.post<void>('/train/threat-check-notice/dismiss').then(() => undefined),
  /** Dismisses the Sparring launch notice (204, idempotent, caller-scoped; Phase 288). */
  dismissSparringNotice: () =>
    apiClient.post<void>('/train/sparring-notice/dismiss').then(() => undefined),
  /** Weekly Points + Accuracy boards. `sessionId` (score screen only)
   * asks the server to fill `rank_without_session`; omitted for the landing card. */
  getLeaderboard: (sessionId?: number) =>
    apiClient
      .get<TrainLeaderboardResponse>('/train/leaderboard', {
        params: sessionId !== undefined ? { session_id: sessionId } : undefined,
      })
      .then(r => r.data),
  /** One page of the mastered or parked puzzles, newest first. Read-only: no session. */
  getArchive: (params: { list: ArchiveList; limit: number; offset: number }) =>
    apiClient.get<TrainArchiveResponse>('/train/archive', { params }).then(r => r.data),
  /** Medals won in closed weeks that the user has not celebrated yet. */
  getUnclaimedMedals: () =>
    apiClient.get<UnclaimedMedalsResponse>('/train/medals/unclaimed').then(r => r.data),
  /** Records the shown medals as celebrated (Claim or dismiss).
   * Idempotent server-side; resolves to undefined (204). */
  claimMedals: (medals: MedalKey[]) =>
    apiClient.post<void>('/train/medals/claim', { medals }).then(() => undefined),
  /** Stamps one onboarding step: `intro` and `sr_explained` set a "seen"
   * watermark on stepper completion; `reveal_tour_1`, `reveal_tour_2` and
   * `reveal_tour_3` each finish one part of the reveal tour and advance the
   * server's forward-only `reveal_tour_stage` counter. Returns the full
   * settings response so `useTrainOnboarding`'s `onSuccess` can refresh the
   * shared cache with no extra fetch. */
  stampOnboarding: (step: OnboardingStep) =>
    apiClient.post<TrainSettingsResponse>(`/train/onboarding/${step}`).then(r => r.data),
};

// ─── Blunder-check API ────────────────────────────────────────────────────────

/** Beta-only blunder-check drill (Phase 249). The server grades every answer and owns the points. */
export const blunderCheckApi = {
  /** The caller's open session, or null when there is none. */
  getOpenSession: () =>
    apiClient.get<BlunderCheckSessionResponse | null>('/blunder-check/sessions/open').then(r => r.data),
  /** Resumes the open session, else composes a new one (409 when nothing is composable). */
  composeOrResumeSession: () =>
    apiClient.post<BlunderCheckSessionResponse>('/blunder-check/sessions').then(r => r.data),
  /**
   * Starts (or reloads) one window; returns the lead-in, answered moves and the open prompt.
   * A fresh window comes back paused on its Ready gate (`awaiting_ready`), with no clock running.
   */
  startWindow: (sessionId: number, position: number) =>
    apiClient
      .post<WindowStartResponse>(`/blunder-check/sessions/${sessionId}/windows/${position}/start`)
      .then(r => r.data),
  /** Ready: issues the first prompt and starts its clock. Idempotent, a repeat reports the real time left. */
  beginWindow: (sessionId: number, position: number) =>
    apiClient
      .post<WindowStartResponse>(`/blunder-check/sessions/${sessionId}/windows/${position}/begin`)
      .then(r => r.data),
  /** Answers the open prompt; 409 `stale_prompt` means re-fetch the window via startWindow. */
  answer: (sessionId: number, position: number, data: AnswerRequest) =>
    apiClient
      .post<AnswerResponse>(`/blunder-check/sessions/${sessionId}/windows/${position}/answers`, data)
      .then(r => r.data),
  /** Grades the better move after a caught or missed blunder; 409 `better_move_done` / `no_better_move` / `session_closed`. */
  submitBetterMove: (sessionId: number, position: number, data: BetterMoveRequest) =>
    apiClient
      .post<BetterMoveResponse>(`/blunder-check/sessions/${sessionId}/windows/${position}/better-move`, data)
      .then(r => r.data),
  /** The solution of an ended window (409 `window_open` while it is still running). */
  getSolution: (sessionId: number, position: number) =>
    apiClient
      .get<WindowSolution>(`/blunder-check/sessions/${sessionId}/windows/${position}/solution`)
      .then(r => r.data),
  /** Closes the session once every window has ended. */
  finishSession: (sessionId: number) =>
    apiClient
      .post<SessionResultResponse>(`/blunder-check/sessions/${sessionId}/finish`)
      .then(r => r.data),
};

// ─── Threat Check API ─────────────────────────────────────────────────────────

/** Threat Check drill (Phase 273; for everyone since Phase 282). The server grades every answer
 * and owns the points. */
export const threatCheckApi = {
  /** The Train landing asks for a first session to be prepared, so the first Start does not wait
   * (Phase 282 D-18). Answers 204; the server decides whether anything is to do. */
  prepareSession: () => apiClient.post<void>('/threat-check/sessions/prepare').then(() => undefined),
  getOpenSession: () =>
    apiClient.get<ThreatCheckSessionResponse | null>('/threat-check/sessions/open').then(r => r.data),
  /** Resumes the open session, else starts the prepared one or composes one (409 without supply). */
  startSession: () =>
    apiClient.post<ThreatCheckSessionResponse>('/threat-check/sessions').then(r => r.data),
  startWindow: (sessionId: number, position: number) =>
    apiClient
      .post<ThreatWindowStartResponse>(`/threat-check/sessions/${sessionId}/windows/${position}/start`)
      .then(r => r.data),
  /** Ready: issues the first question. Idempotent. */
  beginWindow: (sessionId: number, position: number) =>
    apiClient
      .post<ThreatWindowStartResponse>(`/threat-check/sessions/${sessionId}/windows/${position}/begin`)
      .then(r => r.data),
  answer: (sessionId: number, position: number, data: ThreatAnswerRequest) =>
    apiClient
      .post<ThreatAnswerResponse>(`/threat-check/sessions/${sessionId}/windows/${position}/answers`, data)
      .then(r => r.data),
  /** The one move after the last question (Phase 282 D-33); 409 when it was already played. */
  submitBetterMove: (sessionId: number, position: number, data: BetterMoveRequest) =>
    apiClient
      .post<BetterMoveResponse>(`/threat-check/sessions/${sessionId}/windows/${position}/better-move`, data)
      .then(r => r.data),
  /** The key and lines of the reached questions (409 while the window is open). */
  getSolution: (sessionId: number, position: number) =>
    apiClient
      .get<ThreatWindowSolution>(`/threat-check/sessions/${sessionId}/windows/${position}/solution`)
      .then(r => r.data),
  finishSession: (sessionId: number) =>
    apiClient.post<ThreatSessionResult>(`/threat-check/sessions/${sessionId}/finish`).then(r => r.data),
  /** Phase 282 D-13: report a disagreement with one question's key (replaces an earlier one). */
  report: (sessionId: number, position: number, data: ThreatReportRequest) =>
    apiClient
      .post<ThreatReportRequest>(`/threat-check/sessions/${sessionId}/windows/${position}/reports`, data)
      .then(r => r.data),
  /** D-68: the grader's threats at any analysis-board position (the Threat arrows setting). */
  getPositionThreats: (fen: string, signal?: AbortSignal) =>
    apiClient
      .get<PositionThreatsResponse>('/threat-check/position-threats', { params: { fen }, signal })
      .then(r => r.data),
};

// ─── Sparring API (Phase 288) ─────────────────────────────────────────────────

/** Start and summary are ordinary requests; the summary waits up to 6 s for the last grades. */
const SPARRING_REQUEST_TIMEOUT_MS = 15_000;
/** A turn and a move answer when their grade is there, after 20 s at the latest. */
const SPARRING_GRADE_TIMEOUT_MS = 25_000;

/**
 * A scored game against a bot. The game itself runs in the browser and is stored by `botsApi.storeGame`, which
 * also closes the Sparring game. Every call may fail: the game goes on without it.
 */
export const sparringApi = {
  /** Uses a slot of the day. 409 `daily_limit` or `mode_off`; the same uuid returns the same game. */
  startGame: (data: StartSparringRequest) =>
    apiClient
      .post<SparringGameResponse>('/sparring/games', data, { timeout: SPARRING_REQUEST_TIMEOUT_MS })
      .then(r => r.data),
  /** The position in front of the player, sent when the bot has chosen its move. */
  openTurn: (gameUuid: string, data: SparringTurnRequest, signal?: AbortSignal) =>
    apiClient
      .post<SparringTurnResponse>(`/sparring/games/${gameUuid}/turn`, data, {
        timeout: SPARRING_GRADE_TIMEOUT_MS,
        signal,
      })
      .then(r => r.data),
  /** The threat answer; with live feedback on, the verdict or `late`. */
  answer: (gameUuid: string, data: SparringAnswerRequest) =>
    apiClient
      .post<SparringTurnResponse>(`/sparring/games/${gameUuid}/answer`, data, {
        timeout: SPARRING_GRADE_TIMEOUT_MS,
      })
      .then(r => r.data),
  /** The confirmed move; with live feedback on, its grade. */
  move: (gameUuid: string, data: SparringMoveRequest) =>
    apiClient
      .post<SparringTurnResponse>(`/sparring/games/${gameUuid}/move`, data, {
        timeout: SPARRING_GRADE_TIMEOUT_MS,
      })
      .then(r => r.data),
  /** The score of a game that is over (409 `not_finished` before that). */
  getSummary: (gameUuid: string) =>
    apiClient
      .get<SparringSummaryResponse>(`/sparring/games/${gameUuid}/summary`, {
        timeout: SPARRING_REQUEST_TIMEOUT_MS,
      })
      .then(r => r.data),
  /** The player's belts; judges the wins that still wait for it (Phase 291). */
  getBelts: () => apiClient.get<SparringBeltsResponse>('/sparring/belts').then(r => r.data),
  /** The modal of these belts was shown. */
  celebrateBelts: (belts: SparringBeltKey[]): Promise<void> =>
    apiClient.post('/sparring/belts/celebrate', { belts }).then(() => undefined),
  /** The turns of a finished Sparring game, by Library game id (D9, D-70). Empty for others. */
  getReview: (gameId: number) =>
    apiClient.get<SparringReviewResponse>(`/sparring/review/${gameId}`).then(r => r.data),
  /** Phase 292: disagree with the grade of a turn that lost points; a second report replaces the first. */
  reportTurn: (gameId: number, ply: number, data: DisagreeReportData) =>
    apiClient
      .post<DisagreeReportData>(`/sparring/review/${gameId}/turns/${ply}/report`, data)
      .then(r => r.data),
};

/**
 * The transport for EVERY review flush: Next, page hidden, unload and screen
 * unmount (Next included, so a Next flush survives the page navigating away
 * right after it). Fire-and-forget: a keepalive request outlives the
 * page. Not the navigator beacon API: it cannot set an Authorization header,
 * so with Bearer auth it would 401. Not `apiClient`: its 401 interceptor
 * redirects to /login and clears the query cache, wrong during an unload or in
 * a background tab. The URL is relative, so the token only ever goes same-origin.
 * The body may carry the late `phone_grade` record.
 */
export function postReviewKeepalive(sessionId: number, position: number, body: ReviewRequest): void {
  const token = localStorage.getItem(AUTH_TOKEN_STORAGE_KEY);
  if (token === null) return;
  fetch(`${API_BASE_URL}/train/sessions/${sessionId}/solves/${position}/review`, {
    method: 'POST',
    keepalive: true,
    headers: { 'Content-Type': 'application/json', Authorization: `Bearer ${token}` },
    body: JSON.stringify(body),
  })
    .then((response) => {
      // A 5xx is a server bug whatever triggered the flush; a 4xx (expired token
      // after logout, row gone) and a gateway status during a deploy restart are
      // expected and not captured. Constant message, variable data in context
      // (frontend/CLAUDE.md grouping rule).
      if (
        response.status >= SERVER_ERROR_MIN_STATUS &&
        !isGatewayStatus(response.status)
      ) {
        Sentry.captureException(new Error('Train review keepalive flush failed'), {
          tags: { source: 'train-review-keepalive' },
          contexts: { train_review: { status: response.status } },
        });
      }
    })
    .catch(() => {
      // A network rejection (unload abort, offline) is expected, never captured
      // (frontend/CLAUDE.md "skip expected failures").
    });
}

// ─── Push API ─────────────────────────────────────────────────────────────────

/**
 * Deliberately NO `unsubscribe` method. Toggling reminders off silences them
 * inside FlawChess and keeps the stored `push_subscriptions` row (the user
 * stays reachable if they turn them back on), so no application code may ever
 * call `POST /push/unsubscribe`: an exported-but-uncalled method would invite
 * exactly that regression. Do not add one.
 *
 * `devTriggerReminder` is the admin panel's manual delivery test. The backend
 * 404s it outside `ENVIRONMENT=development`, so its only caller gates
 * on `import.meta.env.DEV`.
 */
export const pushApi = {
  getVapidPublicKey: () =>
    apiClient.get<VapidPublicKeyResponse>('/push/vapid-public-key').then(r => r.data),
  subscribe: (data: PushSubscribeRequest) =>
    apiClient.post<PushSubscribeResponse>('/push/subscribe', data).then(r => r.data),
  devTriggerReminder: () =>
    apiClient.post<DevTriggerReminderResponse>('/push/dev/trigger-reminder').then(r => r.data),
};

// ─── Library API ──────────────────────────────────────────────────────────────

/** Query params of /library/flaw-comparison and /library/facepalm-comparison (same game set). */
type FlawComparisonParams = {
  time_control?: string[] | null;
  platform?: string[] | null;
  from_date?: string | null;
  to_date?: string | null;
  rated?: boolean | null;
  opponent_strength?: OpponentStrengthRange;
  color?: string | null;
  severity?: FlawSeverityFilter[];
  // Library "Pasted" opt-in, off by default.
  include_pasted?: boolean;
};

export const libraryApi = {
  getGames: (params: {
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
    color?: string | null;
    // severity and tag are multi-value: serialized as severity=blunder&severity=mistake
    // (paramsSerializer indexes:null on apiClient ensures no bracket notation)
    severity?: FlawSeverityFilter[];
    tag?: string[];
    // Tactic filters on the Games tab (mirrors getFlaws). The
    // tactic family tag group is repeated as tactic_family=fork&...; orientation is
    // omitted when 'either'; depth bounds are sent when present (the backend EXISTS
    // ignores all three unless ≥1 tactic_family is selected).
    tactic_family?: string[];
    tactic_orientation?: string;
    min_tactic_depth?: number;
    max_tactic_depth?: number;
    // "has gem" / "has great" Library filter toggles, each
    // independent (union at the backend when both are true); omitted when false.
    has_gem?: boolean;
    has_great?: boolean;
    // Library "Pasted" opt-in, off by default.
    include_pasted?: boolean;
    offset?: number;
    limit?: number;
  }) =>
    apiClient.get<LibraryGamesResponse>('/library/games', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
        ...(params.tag && params.tag.length > 0 ? { tag: params.tag } : {}),
        ...(params.tactic_family && params.tactic_family.length > 0
          ? { tactic_family: params.tactic_family }
          : {}),
        ...(params.tactic_orientation && params.tactic_orientation !== 'either'
          ? { tactic_orientation: params.tactic_orientation }
          : {}),
        ...(params.min_tactic_depth != null ? { min_tactic_depth: params.min_tactic_depth } : {}),
        ...(params.max_tactic_depth != null ? { max_tactic_depth: params.max_tactic_depth } : {}),
        ...(params.has_gem ? { has_gem: true } : {}),
        ...(params.has_great ? { has_great: true } : {}),
        offset: params.offset ?? 0,
        limit: params.limit ?? 20,
      },
    }).then(r => ({ ...r.data, games: r.data.games.map(toListPlies) })),

  getFlawStats: (params: {
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
    color?: string | null;
    severity?: FlawSeverityFilter[];
    // Library "Pasted" opt-in, off by default.
    include_pasted?: boolean;
  }) =>
    apiClient.get<FlawStatsResponse>('/library/flaw-stats', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
      },
    }).then(r => r.data),

  getFlawComparison: (params: FlawComparisonParams) =>
    apiClient.get<FlawComparisonResponse>('/library/flaw-comparison', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
      },
    }).then(r => r.data),

  // 257 D-21: the facepalm rows of "You vs. your opponents", split from /flaw-comparison so
  // the rest of the section never waits on the facepalm score. Same params.
  getFacepalmComparison: (params: FlawComparisonParams) =>
    apiClient.get<FacepalmComparisonResponse>('/library/facepalm-comparison', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
      },
    }).then(r => r.data),

  getTacticComparison: (params: {
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
    color?: string | null;
    severity?: FlawSeverityFilter[];
    tactic_families?: string[];
    // Library "Pasted" opt-in, off by default.
    include_pasted?: boolean;
  }) =>
    apiClient.get<TacticComparisonResponse>('/library/tactic-comparison', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
        ...(params.tactic_families && params.tactic_families.length > 0
          ? { tactic_families: params.tactic_families }
          : {}),
      },
    }).then(r => r.data),

  getFlaws: (params: {
    time_control?: string[] | null;
    platform?: string[] | null;
    from_date?: string | null;
    to_date?: string | null;
    rated?: boolean | null;
    opponent_strength?: OpponentStrengthRange;
    color?: string | null;
    // severity and tag are multi-value: serialized as severity=blunder&severity=mistake
    // (paramsSerializer indexes:null on apiClient ensures no bracket notation)
    severity?: FlawSeverityFilter[];
    tag?: string[];
    // Flaw-level tactic motif family filter, repeated as tactic_family=fork&...
    tactic_family?: string[];
    // Orientation filter ('either'|'missed'|'allowed'); omit when 'either'.
    tactic_orientation?: string;
    // Inclusive tactic-depth range bounds (0-based ply, 0..11).
    min_tactic_depth?: number;
    max_tactic_depth?: number;
    // Library "Pasted" opt-in, off by default.
    include_pasted?: boolean;
    offset?: number;
    limit?: number;
  }) =>
    apiClient.get<LibraryFlawsResponse>('/library/flaws', {
      params: {
        ...buildFilterParams(params),
        ...(params.severity && params.severity.length > 0 ? { severity: params.severity } : {}),
        ...(params.tag && params.tag.length > 0 ? { tag: params.tag } : {}),
        ...(params.tactic_family && params.tactic_family.length > 0
          ? { tactic_family: params.tactic_family }
          : {}),
        // Orientation: omit when 'either' (default, no param needed)
        ...(params.tactic_orientation && params.tactic_orientation !== 'either'
          ? { tactic_orientation: params.tactic_orientation }
          : {}),
        // Depth range: both bounds sent when present (0 is valid).
        ...(params.min_tactic_depth != null ? { min_tactic_depth: params.min_tactic_depth } : {}),
        ...(params.max_tactic_depth != null ? { max_tactic_depth: params.max_tactic_depth } : {}),
        offset: params.offset ?? 0,
        limit: params.limit ?? 20,
      },
    }).then(r => r.data),

  getTacticLines: (gameId: number, ply: number) =>
    apiClient
      .get<TacticLinesResponse>(`/library/flaws/${gameId}/${ply}/tactic-lines`)
      .then(r => r.data),

  // Phase 266: score and type of a blunder tried out in an Analysis sideline. Stateless on the
  // server: the body carries the browser's own engine lines and Maia probabilities.
  postFacepalmScore: (body: FacepalmScoreRequest) =>
    apiClient.post<FacepalmScoreResponse>('/library/facepalm-score', body).then(r => r.data),

  // Takes no query params.
  getGame: (gameId: number) =>
    apiClient.get<GameFlawCard>(`/library/games/${gameId}`).then(r => toListPlies(r.data)),
};
