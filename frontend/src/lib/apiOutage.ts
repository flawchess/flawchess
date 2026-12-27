import { queryClient } from '@/lib/queryClient';

/**
 * Notices when the API is down for longer than a normal restart (Phase 290 D-15).
 *
 * Caddy serves the app itself, so during a long migration the page loads and only `/api/*` answers
 * 502. The API client reports such a response here. A status alone is no proof (some endpoints
 * answer 503 on purpose, e.g. without an engine), so `/api/health` decides: while it fails too the
 * watch keeps polling, after a while the notice shows, and once the API is back the notice goes
 * away and what failed is fetched again.
 */

/** Caddy answers these while the backend is not reachable (and `/api/health` 503 without a DB). */
const CADDY_GATEWAY_STATUSES: ReadonlySet<number> = new Set([502, 503, 504]);
/** Cloudflare's own range for an origin it cannot reach. A deploy replaces Caddy too: for a few
 * seconds in the middle of the 502s Cloudflare answers 521. */
const CLOUDFLARE_ORIGIN_STATUS_MIN = 520;
const CLOUDFLARE_ORIGIN_STATUS_MAX = 530;

const HEALTH_URL = '/api/health';
/** A probe without an answer must not stop the polling. */
export const HEALTH_TIMEOUT_MS = 5_000;
/** A normal deploy restart stays below this and shows nothing (up to 17 s of errors, Sentry 2026-12). */
export const OUTAGE_NOTICE_DELAY_MS = 25_000;
export const OUTAGE_POLL_INTERVAL_MS = 3_000;

/** Whether the answer comes from a proxy in front of a backend that is not there. */
export function isGatewayStatus(status: number): boolean {
  return (
    CADDY_GATEWAY_STATUSES.has(status) ||
    (status >= CLOUDFLARE_ORIGIN_STATUS_MIN && status <= CLOUDFLARE_ORIGIN_STATUS_MAX)
  );
}

let noticeVisible = false;
let dismissed = false;
let watching = false;
const listeners = new Set<() => void>();
const recoveryListeners = new Set<() => void>();

function setNoticeVisible(visible: boolean): void {
  if (noticeVisible === visible) return;
  noticeVisible = visible;
  listeners.forEach((listener) => listener());
}

async function isApiReachable(): Promise<boolean> {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), HEALTH_TIMEOUT_MS);
  try {
    const response = await fetch(HEALTH_URL, { cache: 'no-store', signal: controller.signal });
    return response.ok;
  } catch {
    // Offline, too slow, or the connection dropped mid-outage: expected here, keep polling.
    return false;
  } finally {
    clearTimeout(timer);
  }
}

async function watchUntilReachable(): Promise<void> {
  let lastSeenAt = Date.now();
  let downMs = 0;
  let wasDown = false;
  dismissed = false;
  while (!(await isApiReachable())) {
    // Only the time that was really watched counts: a phone that sleeps through a restart and
    // wakes without a network would otherwise announce maintenance at once.
    const now = Date.now();
    downMs += Math.min(now - lastSeenAt, OUTAGE_POLL_INTERVAL_MS + HEALTH_TIMEOUT_MS);
    lastSeenAt = now;
    wasDown = true;
    if (!dismissed && downMs >= OUTAGE_NOTICE_DELAY_MS) setNoticeVisible(true);
    await new Promise((resolve) => setTimeout(resolve, OUTAGE_POLL_INTERVAL_MS));
  }
  watching = false;
  setNoticeVisible(false);
  if (!wasDown) return;
  // Queries that failed meanwhile have used up their retries and would stay in their error state.
  // Only those: a refetch of healthy data can fail again and take a page down with its state.
  await queryClient.invalidateQueries({ predicate: (query) => query.state.status === 'error' });
  recoveryListeners.forEach((listener) => listener());
}

/** Called by the API client for every gateway status; starts one watch at a time. */
export function reportGatewayError(): void {
  if (watching) return;
  watching = true;
  void watchUntilReachable();
}

/** Hides the notice until the next outage (a board stays usable without the API). */
export function dismissOutageNotice(): void {
  dismissed = true;
  setNoticeVisible(false);
}

/** For a page that loads through a mutation, which `invalidateQueries` does not repeat. */
export function subscribeToApiRecovery(listener: () => void): () => void {
  recoveryListeners.add(listener);
  return () => recoveryListeners.delete(listener);
}

export function subscribeToApiOutage(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function isApiOutageNoticeVisible(): boolean {
  return noticeVisible;
}
