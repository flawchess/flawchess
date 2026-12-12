/**
 * threatCheckSolutionMarker: which Threat Check solution is on screen (Phase 282 D-23).
 *
 * Written when a window's solution opens and cleared by its Next. After a reload, or the browser
 * back button from the solution's Analyze link, the host finds the marker and opens that solution
 * again without a click, as Blunder Check does (`blunderCheckSolutionCache.ts`). Only a pointer
 * is kept: the server serves the solution of any ended window, and decides by itself that a
 * resume opens it (the window after it was never started), so a closed tab or a second device
 * get the solution too, through Resume.
 *
 * sessionStorage on purpose: a per-tab navigation aid, not durable data. The host checks the
 * marker against the caller's open session and drops a mismatch.
 */

import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import type { ThreatCheckSessionResponse } from '@/types/threatCheck';

const STORAGE_KEY = 'threat_check_solution_open';

export interface ThreatSolutionMarker {
  sessionId: number;
  position: number;
  /** The window's host, so the reopened solution shows the same bot. */
  personaId: PersonaId;
}

export function saveThreatSolutionMarker(marker: ThreatSolutionMarker): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(marker));
  } catch {
    // Best-effort: a storage failure only means a reload lands on the start card.
  }
}

function isMarker(value: unknown): value is ThreatSolutionMarker {
  if (typeof value !== 'object' || value === null) return false;
  const { sessionId, position, personaId } = value as Record<string, unknown>;
  return (
    Number.isInteger(sessionId) &&
    Number.isInteger(position) &&
    typeof personaId === 'string' &&
    personaId in PERSONA_REGISTRY
  );
}

export function readThreatSolutionMarker(): ThreatSolutionMarker | null {
  try {
    const raw = sessionStorage.getItem(STORAGE_KEY);
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    return isMarker(parsed) ? parsed : null;
  } catch {
    return null;
  }
}

export function clearThreatSolutionMarker(): void {
  try {
    sessionStorage.removeItem(STORAGE_KEY);
  } catch {
    // Best-effort, see saveThreatSolutionMarker.
  }
}

/**
 * D-23: the window whose solution a resume opens, null when the session goes on with a drill.
 * The last ended window's Next was never pressed while the window after it is still `pending`
 * (the drill starts its window as it mounts), or, for the last window, while the session is open
 * at all (its Next finishes the session).
 */
export function unseenSolutionPosition(session: ThreatCheckSessionResponse): number | null {
  const upcoming = session.current_position ?? session.window_count;
  if (upcoming === 0) return null;
  const next = session.windows.find((w) => w.position === upcoming);
  if (next !== undefined && next.state !== 'pending') return null;
  return upcoming - 1;
}
