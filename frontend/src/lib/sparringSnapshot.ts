/**
 * sparringSnapshot: what a Sparring game in progress keeps on the device next to the bot game's own
 * snapshot (Phase 288 D-18): the settings of the routine, its state, and the moves the server has
 * not confirmed yet.
 *
 * The bot game itself (position, clocks) stays in `botGameSnapshot.ts`, under a scope of its own
 * (`sparringSnapshotOwner`), so a regular bot game and a Sparring game can be open side by side.
 * The two are read together and belong together by the game's uuid.
 */

import * as Sentry from '@sentry/react';
import type { BotGameSettings } from '@/hooks/useBotGame';
import { clearSnapshot, newGameSnapshot, readSnapshot, writeSnapshot } from '@/lib/botGameSnapshot';
import type { BotGameSnapshot } from '@/lib/botGameSnapshot';
import { INITIAL_ROUTINE } from '@/lib/sparringRoutine';
import type { RoutineState, SparringConfig } from '@/lib/sparringRoutine';
import type { SparringMoveRequest } from '@/types/sparring';

/** Bumping this drops every stored routine, and with it the game: a hard drop, no migration. */
const SPARRING_SNAPSHOT_VERSION = 2;
const SPARRING_SNAPSHOT_KEY_PREFIX = 'flawchess_sparring_game:';
const BOT_SNAPSHOT_SCOPE = 'sparring:';

export interface SparringSnapshot {
  version: number;
  gameUuid: string;
  config: SparringConfig;
  routine: RoutineState;
  /** Played moves the server has not confirmed, oldest first. */
  outbox: SparringMoveRequest[];
}

/** A game that can be continued on this device. */
export interface ResumableSparringGame {
  game: BotGameSnapshot;
  sparring: SparringSnapshot;
}

function storageKey(ownerKey: string | null): string {
  return `${SPARRING_SNAPSHOT_KEY_PREFIX}${ownerKey ?? 'anon'}`;
}

/** The scope the bot game of a Sparring game is saved under. */
export function sparringSnapshotOwner(ownerKey: string | null): string {
  return `${BOT_SNAPSHOT_SCOPE}${ownerKey ?? 'anon'}`;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isSnapshot(value: unknown): value is SparringSnapshot {
  if (!isObject(value) || !isObject(value.config) || !isObject(value.routine)) return false;
  const { config, routine } = value;
  return (
    typeof value.gameUuid === 'string' &&
    Array.isArray(value.outbox) &&
    [config.threat, config.critical, config.blunder, config.liveFeedback].every(
      (flag) => typeof flag === 'boolean',
    ) &&
    'turn' in routine &&
    isObject(routine.points)
  );
}

function readSparring(ownerKey: string | null): SparringSnapshot | null {
  if (typeof localStorage === 'undefined') return null;
  try {
    const raw = localStorage.getItem(storageKey(ownerKey));
    if (raw === null) return null;
    const parsed: unknown = JSON.parse(raw);
    if (!isObject(parsed) || parsed.version !== SPARRING_SNAPSHOT_VERSION) return null;
    if (isSnapshot(parsed)) return parsed;
    throw new Error('sparring snapshot has an invalid shape');
  } catch (error) {
    clearSparringSnapshot(ownerKey);
    Sentry.captureException(error, { tags: { source: 'sparring' } });
    return null;
  }
}

/** The game in progress, or null. Halves that do not belong together are dropped. */
export function readResumableGame(ownerKey: string | null): ResumableSparringGame | null {
  const game = readSnapshot(sparringSnapshotOwner(ownerKey));
  const sparring = readSparring(ownerKey);
  if (game !== null && sparring !== null && game.gameUuid === sparring.gameUuid) {
    return { game, sparring };
  }
  if (game !== null || sparring !== null) clearResumableGame(ownerKey);
  return null;
}

/** Whether a game is in progress here, without reading it (the Train card's Resume). */
export function hasOpenSparringGame(ownerKey: string | null): boolean {
  if (typeof localStorage === 'undefined') return false;
  try {
    return localStorage.getItem(storageKey(ownerKey)) !== null;
  } catch {
    return false;
  }
}

/** Silently does nothing when storage is full or blocked: the game then has no resume. */
export function writeSparringSnapshot(
  ownerKey: string | null,
  snapshot: Omit<SparringSnapshot, 'version'>,
): void {
  if (typeof localStorage === 'undefined') return;
  try {
    localStorage.setItem(
      storageKey(ownerKey),
      JSON.stringify({ version: SPARRING_SNAPSHOT_VERSION, ...snapshot }),
    );
  } catch {
    // QuotaExceededError / Safari private mode
  }
}

/**
 * Writes the game in progress, not a game that is over or was replaced. Bug fix (Phase 288 review):
 * the answer to the last move can arrive after the end of the game, and brought it back as "Resume".
 */
export function updateSparringSnapshot(
  ownerKey: string | null,
  snapshot: Omit<SparringSnapshot, 'version'>,
): void {
  if (readSparring(ownerKey)?.gameUuid !== snapshot.gameUuid) return;
  writeSparringSnapshot(ownerKey, snapshot);
}

/** A game the server has just opened, before its first move. Never over a game that is there already. */
export function writeStartedGame(
  ownerKey: string | null,
  { gameUuid, settings, config }: { gameUuid: string; settings: BotGameSettings; config: SparringConfig },
): void {
  if (hasOpenSparringGame(ownerKey)) return;
  writeSnapshot(sparringSnapshotOwner(ownerKey), newGameSnapshot(gameUuid, settings));
  writeSparringSnapshot(ownerKey, { gameUuid, config, routine: INITIAL_ROUTINE, outbox: [] });
}

export function clearSparringSnapshot(ownerKey: string | null): void {
  if (typeof localStorage === 'undefined') return;
  try {
    localStorage.removeItem(storageKey(ownerKey));
  } catch {
    // best effort
  }
}

export function clearResumableGame(ownerKey: string | null): void {
  clearSnapshot(sparringSnapshotOwner(ownerKey));
  clearSparringSnapshot(ownerKey);
}
