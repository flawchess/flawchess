/**
 * useThreatCheckSession: the open-session query and the drill's mutations (Phase 273).
 *
 * Thin transport: every grade and point total comes from the server. No Sentry calls here,
 * the global QueryCache / MutationCache handlers report failures (frontend/CLAUDE.md).
 */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { threatCheckApi } from '@/api/client';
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
/**
 * The 409s an answer can meet when the question was settled first (the clock ran out on the
 * server, the drill is open on a second device). The drill re-reads the window, so they stay
 * out of Sentry (`lib/queryClient.ts`). Mirrors the reasons in `threat_check_service.py`.
 */
const ANSWER_CONFLICT_DETAILS: readonly string[] = [
  'Question already answered',
  'No open question',
  'Not the open question',
];

interface WindowRef {
  sessionId: number;
  position: number;
}

interface AnswerVariables extends WindowRef {
  body: ThreatAnswerRequest;
}

interface ReportVariables extends WindowRef {
  body: ThreatReportRequest;
}

export function useThreatCheckSession() {
  const queryClient = useQueryClient();
  const refresh = (): Promise<void> =>
    queryClient.invalidateQueries({ queryKey: OPEN_SESSION_QUERY_KEY });

  const openSession = useQuery<ThreatCheckSessionResponse | null>({
    queryKey: OPEN_SESSION_QUERY_KEY,
    queryFn: threatCheckApi.getOpenSession,
  });

  const startSession = useMutation<ThreatCheckSessionResponse>({
    mutationFn: threatCheckApi.startSession,
    onSuccess: refresh,
    meta: { expectedConflictDetails: [NO_SUPPLY_DETAIL] },
  });

  const startWindow = useMutation<ThreatWindowStartResponse, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.startWindow(sessionId, position),
  });

  const beginWindow = useMutation<ThreatWindowStartResponse, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.beginWindow(sessionId, position),
  });

  const answer = useMutation<ThreatAnswerResponse, Error, AnswerVariables>({
    mutationFn: ({ sessionId, position, body }) => threatCheckApi.answer(sessionId, position, body),
    meta: { expectedConflictDetails: ANSWER_CONFLICT_DETAILS },
  });

  const solution = useMutation<ThreatWindowSolution, Error, WindowRef>({
    mutationFn: ({ sessionId, position }) => threatCheckApi.getSolution(sessionId, position),
  });

  // Phase 282 D-13: the stored row is the record, so nothing else is sent or invalidated.
  const report = useMutation<ThreatReportRequest, Error, ReportVariables>({
    mutationFn: ({ sessionId, position, body }) => threatCheckApi.report(sessionId, position, body),
  });

  const finish = useMutation<ThreatSessionResult, Error, number>({
    mutationFn: threatCheckApi.finishSession,
    onSuccess: refresh,
  });

  return { openSession, startSession, startWindow, beginWindow, answer, solution, report, finish };
}

export type ThreatCheckSession = ReturnType<typeof useThreatCheckSession>;
