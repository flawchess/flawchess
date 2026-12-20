/**
 * Recognises a client connection that dropped while an engine asset was
 * downloading. Shared by the modules that fetch engine assets on the main
 * thread (`stockfishWorkerSource.ts`, `ortRuntimeSource.ts`): both degrade to
 * the direct path on their own, so this failure is unactionable in Sentry.
 */

/**
 * Browser wordings for a fetch/stream TypeError caused by the network
 * (WebKit, Chromium, Firefox). Matched by message, not by `TypeError` alone,
 * so a genuine TypeError bug (e.g. a missing `URL.createObjectURL`) is still
 * reported. HTTP-status and truncation failures throw a plain `Error` and are
 * always reported.
 */
const TRANSIENT_NETWORK_ERROR_PATTERN =
  /^(load failed|network error|failed to fetch|networkerror when attempting to fetch resource\.?|error in input stream|the network connection was lost\.?)$/i;

export function isTransientNetworkError(err: unknown): boolean {
  return err instanceof TypeError && TRANSIENT_NETWORK_ERROR_PATTERN.test(err.message);
}
