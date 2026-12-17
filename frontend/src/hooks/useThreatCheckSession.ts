/**
 * useThreatCheckSession: the open-session query and the drill's mutations (Phase 273).
 *
 * Thin transport: every grade and point total comes from the server. No Sentry calls here,
 * the global QueryCache / MutationCache handlers report failures (frontend/CLAUDE.md).
 */

import axios from 'axios';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { threatCheckApi } from '@/api/client';
import { TRAIN_PROGRESS_QUERY_KEY } from '@/hooks/useTrainProgress';
import type { BetterMoveRequest, BetterMoveResponse } from '@/types/blunderCheck';
import type {
  ThreatAnswerRequest,
  ThreatAnswerResponse,
  ThreatCheckSessionResponse,
  ThreatReportRequest,
  ThreatSessionResult,
  ThreatWindowSolution,
  ThreatWindowStartResponse,
} from '@/types/threatCheck';

const OPEN_SESSION_QUERY_KEY = ['threat-check', 'open-session'] as const;
/** The 409 the start answers while no window is ready yet: an empty state, not a bug. */
export const NO_SUPPLY_DETAIL = 'No Threat Check windows available yet';
/** The 409 the start answers while the mode is off in the settings (Phase 282 D-16): the card
 * was stale, so the host goes back to it. Mirrors MODE_OFF_DETAIL in `threat_check_service.py`. */
export const MODE_OFF_DETAIL = 'Threat Check is switched off';
/**
 * The 409 a window request answers once the session was closed under the drill: a smaller
 * session size saved on another device, or the session's day ended (Phase 282 D-16). The host
 * finishes the session, which answers the result of what was played. Mirrors
 * SESSION_CLOSED_DETAIL in `threat_check_service.py`.
 */
export const SESSION_CLOSED_DETAIL = 'Session is not open';
/**
 * The 409 a finish answers while a window of the session has not ended: the session was made
 * longer on another device after this one read it. The host re-reads the session and plays on.
 * Mirrors the reason in `threat_check_service.finish_session`.
 */
export const OPEN_WINDOWS_DETAIL = 'Session has open windows';
/**
 * The 409 a solution answers while its window is not over, its better move included. The drill
 * asks for it only after the window, so the session changed underneath: the mode was switched off
 * elsewhere during the better move (a Start today would open it again). The host re-reads the
 * session. Mirrors WINDOW_OPEN_DETAIL in `threat_check_service.py`.
 */
export const WINDOW_OPEN_DETAIL = 'Window is still open';
const HTTP_CONFLICT = 409;
const HTTP_NOT_FOUND = 404;
const HTTP_CLIENT_ERRORS = 400;
const HTTP_SERVER_ERRORS = 500;

/** Whether the server answered and refused the request: sending the same again changes nothing. */
export function isThreatCheckRefusal(error: unknown): boolean {
  const status = axios.isAxiosError(error) ? error.response?.status : undefined;
  return status !== undefined && status >= HTTP_CLIENT_ERRORS && status < HTTP_SERVER_ERRORS;
}

/** Whether `error` is the 409 with this `detail`. */
export function isThreatCheckConflict(error: unknown, detail: string): boolean {
  if (!axios.isAxiosError(error) || error.response?.status !== HTTP_CONFLICT) return false;
  const data = error.response.data as { detail?: unknown } | undefined;
  return data?.detail === detail;
}
/**
 * Whether `error` is a 404: the window is no longer part of the session (a smaller size saved
 * on another device took it out). The host re-reads the session.
 */
export function isThreatCheckNotFound(error: unknown): boolean {
  return axios.isAxiosError(error) && error.response?.status === HTTP_NOT_FOUND;
}
/**
 * The 409s an answer can meet when the question was settled first (the clock ran out on the
 * server, the drill is open on a second device). The drill re-reads the window, so they stay
 * out of Sentry (`lib/queryClient.ts`). Mirrors the reasons in `threat_check_service.py`.
 */
const ANSWER_CONFLICT_DETAILS: readonly string[] = [
  'Question already answered',
  'No open question',
  'Not the open question',
  SESSION_CLOSED_DETAIL,
];
const WINDOW_CONFLICT_DETAILS: readonly string[] = [SESSION_CLOSED_DETAIL];
/**
 * The 409s a better move can meet (Phase 282 D-33): it was played on a second device, or the
 * session closed. The drill re-reads the window. Mirrors `threat_check_service.py`.
 */
const BETTER_MOVE_CONFLICT_DETAILS: readonly string[] = [
  'Better move already played',
  'No better move to play',
  SESSION_CLOSED_DETAIL,
];

interface WindowRef {
  sessionId: number;
  position: number;
}

interface AnswerVariables extends WindowRef {
  body: ThreatAnswerRequest;
}

interface BetterMoveVariables extends WindowRef {
  body: BetterMoveRequest;
}

interface ReportVariables extends WindowRef {
  body: ThreatReportRequest;
}

/**
 * The Train landing's request to prepare a first session, so the first Start does not wait for
 * one (Phase 282 D-18). The server decides whether anything is to do (mode on, no session
 * waiting, not asked within its cooldown) and answers 204 either way.
 *
 * Review fix (Phase 282): the server used to schedule this inside `GET /train/progress`, which
 * the nav badge reads on every page, so it ran for users who never open Train.
 */
export function usePrepareThreatCheck(): () => void {
  const { mutate } = useMutation({ mutationFn: threatCheckApi.prepareSession });
  return mutate;
}

export function useThreatCheckSession() {
  const queryClient = useQueryClient();
  // Starting and finishing change the Today card's Threat Check row (pending, in progress,
  // done), the hand-off on the score screens and the nav badge, so both refresh the shared
  // train progress query too (Phase 282). Not awaited: a mutation waits for a promise its
  // `onSuccess` returns before it calls the caller's own `onSuccess`, so the first window (and
  // the score) would wait for two reads that neither of them needs.
  const refreshProgress = (): void => {
    void queryClient.invalidateQueries({ queryKey: TRAIN_PROGRESS_QUERY_KEY });
  };
  const refresh = (): void => {
    void queryClient.invalidateQueries({ queryKey: OPEN_SESSION_QUERY_KEY });
    refreshProgress();
  };

  const openSession = useQuery<ThreatCheckSessionResponse | null>({
    queryKey: OPEN_SESSION_QUERY_KEY,
    queryFn: threatCheckApi.getOpenSession,
    // The host resumes from this on a reload or a deep link. Answers move the session on
    // without touching the cache, so a host mounting again (browser Back, then Forward) must
    // not resume from a cached copy that is a window behind.
    refetchOnMount: 'always',
  });

  const startSession = useMutation<ThreatCheckSessionResponse>({
    mutationFn: threatCheckApi.startSession,
    onSuccess: refresh,
    meta: { expectedConflictDetails: [NO_SUPPLY_DETAIL, MODE_OFF_DETAIL] },
  });

  const startWindow = useMutation<ThreatWindowStartResponse, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.startWindow(sessionId, position),
    // Bug fix (Phase 282 review): the first window puts the session under way, but the progress
    // was read before it. Back on the landing the card said Start, and it showed the rules again.
    onSuccess: (_data, { position }) => {
      if (position === 0) refreshProgress();
    },
    meta: { expectedConflictDetails: WINDOW_CONFLICT_DETAILS },
  });

  const beginWindow = useMutation<ThreatWindowStartResponse, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.beginWindow(sessionId, position),
    meta: { expectedConflictDetails: WINDOW_CONFLICT_DETAILS },
  });

  const answer = useMutation<ThreatAnswerResponse, Error, AnswerVariables>({
    mutationFn: ({ sessionId, position, body }) => threatCheckApi.answer(sessionId, position, body),
    meta: { expectedConflictDetails: ANSWER_CONFLICT_DETAILS },
  });

  const betterMove = useMutation<BetterMoveResponse, Error, BetterMoveVariables>({
    mutationFn: ({ sessionId, position, body }) => threatCheckApi.submitBetterMove(sessionId, position, body),
    meta: { expectedConflictDetails: BETTER_MOVE_CONFLICT_DETAILS },
  });

  const solution = useMutation<ThreatWindowSolution, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.getSolution(sessionId, position),
    // Its window has just ended: what is left changed, and the last one completes the day.
    onSuccess: () => refreshProgress(),
    meta: { expectedConflictDetails: [WINDOW_OPEN_DETAIL] },
  });

  // Phase 282 D-13: the stored row is the record, so nothing else is sent or invalidated.
  const report = useMutation<ThreatReportRequest, Error, ReportVariables>({
    mutationFn: ({ sessionId, position, body }) => threatCheckApi.report(sessionId, position, body),
  });

  const finish = useMutation<ThreatSessionResult, Error, number>({
    mutationFn: threatCheckApi.finishSession,
    onSuccess: refresh,
    meta: { expectedConflictDetails: [OPEN_WINDOWS_DETAIL] },
  });

  return { openSession, startSession, startWindow, beginWindow, answer, betterMove, solution, report, finish };
}

export type ThreatCheckSession = ReturnType<typeof useThreatCheckSession>;
