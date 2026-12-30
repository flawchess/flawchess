/**
 * sparringSetupSettings: the last used Sparring setup, per owner in localStorage. Same rules as
 * `botPersonaSetupSettings.ts`: anything unreadable means "no saved setup", reported once.
 */

import * as Sentry from '@sentry/react';
import { MIN_BASE_SECONDS } from '@/generated/sparring';
import { DEFAULT_BOT_MAY_RESIGN } from '@/lib/botDrawGate';
import { TIME_CONTROL_PRESETS } from '@/lib/botTimeControlPresets';
import type { TimeControlPresetLabel } from '@/lib/botTimeControlPresets';
import type { SparringConfig } from '@/lib/sparringRoutine';

const SETTINGS_KEY_PREFIX = 'flawchess_sparring_setup:';

/** D6: 10+0 and slower. */
export const SPARRING_TC_PRESETS = TIME_CONTROL_PRESETS.filter(
  (preset) => preset.baseSeconds >= MIN_BASE_SECONDS,
);

/** D-100: not the bots' 10+0. The questions about double the time a move takes, so 10 minutes without
 * an increment run out around move 35. */
const DEFAULT_SPARRING_TC_LABEL: TimeControlPresetLabel = '10+5';

export type ColorPreference = 'white' | 'black' | 'random';

export interface SparringSetup {
  colorPreference: ColorPreference;
  tcLabel: TimeControlPresetLabel;
  config: SparringConfig;
  botMayResign: boolean;
}

export const DEFAULT_SPARRING_SETUP: SparringSetup = {
  colorPreference: 'random',
  tcLabel: DEFAULT_SPARRING_TC_LABEL,
  config: { threat: true, critical: true, blunder: true, liveFeedback: true },
  botMayResign: DEFAULT_BOT_MAY_RESIGN,
};

/** The three checks; a game needs at least one. */
export type SparringCheck = 'threat' | 'critical' | 'blunder';
export const SPARRING_CHECKS: readonly SparringCheck[] = ['threat', 'critical', 'blunder'];

export function activeChecks(config: SparringConfig): number {
  return SPARRING_CHECKS.filter((check) => config[check]).length;
}

function isObject(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

function isSetup(value: unknown): value is SparringSetup {
  if (!isObject(value) || !isObject(value.config)) return false;
  const { config } = value;
  return (
    ['white', 'black', 'random'].includes(String(value.colorPreference)) &&
    SPARRING_TC_PRESETS.some((preset) => preset.label === value.tcLabel) &&
    typeof value.botMayResign === 'boolean' &&
    [config.threat, config.critical, config.blunder, config.liveFeedback].every(
      (flag) => typeof flag === 'boolean',
    ) &&
    SPARRING_CHECKS.some((check) => config[check] === true)
  );
}

export function readSparringSetup(ownerKey: string | null): SparringSetup {
  if (typeof localStorage === 'undefined') return DEFAULT_SPARRING_SETUP;
  const key = `${SETTINGS_KEY_PREFIX}${ownerKey ?? 'anon'}`;
  try {
    const raw = localStorage.getItem(key);
    if (raw === null) return DEFAULT_SPARRING_SETUP;
    const parsed: unknown = JSON.parse(raw);
    if (isSetup(parsed)) return parsed;
    throw new Error('sparring setup has an invalid shape');
  } catch (error) {
    Sentry.captureException(error, { tags: { source: 'sparring-setup' } });
    try {
      localStorage.removeItem(key);
    } catch {
      // best effort
    }
    return DEFAULT_SPARRING_SETUP;
  }
}

export function writeSparringSetup(ownerKey: string | null, setup: SparringSetup): void {
  if (typeof localStorage === 'undefined') return;
  try {
    localStorage.setItem(`${SETTINGS_KEY_PREFIX}${ownerKey ?? 'anon'}`, JSON.stringify(setup));
  } catch {
    // QuotaExceededError / Safari private mode
  }
}
