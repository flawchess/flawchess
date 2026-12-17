/**
 * threatCheckSolutionMarker: which Threat Check solution is on screen (Phase 282 D-23).
 *
 * Written when a window is over (its last grade is in) and cleared by its Next. After a reload, or the browser
 * back button from the solution's Analyze link, the host finds the marker and opens that solution
 * again without a click, as Blunder Check does (`blunderCheckSolutionCache.ts`). Analyze adds
 * what was on screen (the question, its tree and the moves played, D-31), so Back lands on the
 * same position. The solution itself is not kept: the server serves the solution of any ended
 * window. Between two windows a closed tab or a second device get it too, through Resume (the
 * window after it was never started). After the last one only this marker does: the session is
 * completed by then and its card is done.
 *
 * sessionStorage on purpose: a per-tab navigation aid, not durable data. The host checks the
 * marker against the caller's open session and drops a mismatch.
 */

import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import { isRevealTreeSnapshot } from '@/lib/trainRevealCache';
import type { RevealTreeSnapshot } from '@/lib/trainRevealLines';
import type { ThreatCheckSessionResponse } from '@/types/threatCheck';

const STORAGE_KEY = 'threat_check_solution_open';

/** Which of a question's two trees: after the player's pass, or the question itself. */
export type ThreatSolutionSide = 'pass' | 'game';

/** What a solution had on screen when its Analyze was clicked (D-31): a question or Reply (D-34). */
export type ThreatSolutionView =
  | {
      step: 'question';
      questionIdx: number;
      side: ThreatSolutionSide;
      trees: Record<ThreatSolutionSide, RevealTreeSnapshot>;
    }
  | { step: 'reply'; tree: RevealTreeSnapshot };

export interface ThreatSolutionMarker {
  sessionId: number;
  position: number;
  /** The window's host, so the reopened solution shows the same bot. */
  personaId: PersonaId;
  /** Absent until Analyze was clicked: the solution then opens on its last step. */
  view?: ThreatSolutionView;
}

export function saveThreatSolutionMarker(marker: ThreatSolutionMarker): void {
  try {
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(marker));
  } catch {
    // Best-effort: a storage failure only means a reload lands on the start card.
  }
}

function isView(value: unknown): value is ThreatSolutionView {
  if (typeof value !== 'object' || value === null) return false;
  const { step, questionIdx, side, trees, tree } = value as Record<string, unknown>;
  if (step === 'reply') return isRevealTreeSnapshot(tree);
  if (step !== 'question') return false;
  if (!Number.isInteger(questionIdx) || (side !== 'pass' && side !== 'game')) return false;
  if (typeof trees !== 'object' || trees === null) return false;
  const { pass, game } = trees as Record<string, unknown>;
  return isRevealTreeSnapshot(pass) && isRevealTreeSnapshot(game);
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
    if (!isMarker(parsed)) return null;
    // A malformed view costs only itself: the solution still reopens on its last step.
    if (parsed.view !== undefined && !isView(parsed.view)) {
      const stripped: ThreatSolutionMarker = { ...parsed };
      delete stripped.view;
      return stripped;
    }
    return parsed;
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
 * (the drill starts its window as it mounts). The last window completes the session on the server,
 * so for it the answer is always itself: only the marker says whether its solution is still open.
 */
export function unseenSolutionPosition(session: ThreatCheckSessionResponse): number | null {
  const upcoming = session.current_position ?? session.window_count;
  if (upcoming === 0) return null;
  const next = session.windows.find((w) => w.position === upcoming);
  if (next !== undefined && next.state !== 'pending') return null;
  return upcoming - 1;
}
