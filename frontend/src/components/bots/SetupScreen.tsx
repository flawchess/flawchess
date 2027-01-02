/**
 * SetupScreen — the pre-game setup screen for the Bots page. Composes the ELO, play-style, color, and time-control controls
 * and emits a fully-resolved `BotGameSettings` on Start.
 *
 * This is a pure, self-contained form: it takes a profile-derived ELO
 * default and an `onStart` callback as props (it does NOT call
 * `useUserProfile()` itself — `Bots.tsx` already has the profile and passes
 * `ownerKey` + `normalizedRating` down), so it stays trivially testable
 * without a QueryClient.
 */

import { useCallback, useState } from 'react';
import type { ReactElement } from 'react';
import { Button } from '@/components/ui/button';
import { EloSelector } from '@/components/analysis/EloSelector';
import { MAIA_ELO_LADDER } from '@/lib/maiaEncoding';
import { PlayStyleControl } from '@/components/bots/PlayStyleControl';
import {
  CHIP_BASE_CLASS,
  CHIP_ACTIVE_CLASS,
  CHIP_INACTIVE_CLASS,
} from '@/components/bots/chipStyles';
import {
  readSetupSettings,
  writeSetupSettings,
  resolveDefaultBotElo,
  DEFAULT_BOT_SETUP_SETTINGS,
  type BotSetupSettings,
} from '@/lib/botSetupSettings';
import {
  TIME_CONTROL_PRESETS,
  DEFAULT_TC_PRESET_LABEL,
  findPresetByLabel,
  type TimeControlPreset,
} from '@/lib/botTimeControlPresets';
import type { BotGameSettings } from '@/hooks/useBotGame';
import type { MoverColor } from '@/lib/liveFlaw';
import { DEFAULT_BOT_MAY_RESIGN, POSITION_BOT_MAY_RESIGN } from '@/lib/botDrawGate';
import { sideToMoveLabel, type StartPosition } from '@/lib/playFromHere';
import { BotResignSwitch } from '@/components/bots/BotResignSwitch';
import { trackFeature } from '@/lib/analytics';
import { cn } from '@/lib/utils';

export interface SetupScreenProps {
  /** Owner-scoped localStorage key — `null` degrades to the shared `'anon'` bucket. */
  ownerKey: string | null;
  /** The caller's lichess-blitz-equivalent rating, or `null` for no anchor. */
  normalizedRating: number | null;
  onStart: (settings: BotGameSettings) => void;
  /** The chosen position of "Play from here", read once at mount. The caller puts it into the
   * started game. */
  startPosition?: StartPosition | null;
}

type ColorPreference = BotSetupSettings['colorPreference'];

const TC_BUCKET_ORDER: readonly TimeControlPreset['bucket'][] = ['blitz', 'rapid', 'classical'];

const TC_BUCKET_LABELS: Record<TimeControlPreset['bucket'], string> = {
  blitz: 'Blitz',
  rapid: 'Rapid',
  classical: 'Classical',
};

const COLOR_OPTIONS: ReadonlyArray<{ key: ColorPreference; label: string }> = [
  { key: 'white', label: 'White' },
  { key: 'black', label: 'Black' },
  { key: 'random', label: 'Random' },
];

/** Reverse lookup: seconds -> the matching lichess-style display label, used
 * only to seed the TC chip grid's initial selection from persisted seconds. */
function labelForSeconds(baseSeconds: number, incrementSeconds: number): string {
  const match = TIME_CONTROL_PRESETS.find(
    (preset) => preset.baseSeconds === baseSeconds && preset.incrementSeconds === incrementSeconds,
  );
  return match?.label ?? DEFAULT_TC_PRESET_LABEL;
}

/** `data-testid` for a TC chip, e.g. `setup-tc-rapid-15-10` — `+`/`.` become `-`. */
function tcPresetTestId(bucket: string, label: string): string {
  return `setup-tc-${bucket}-${label.replace(/[+.]/g, '-')}`;
}

interface SetupScreenState {
  botElo: number;
  blend: number;
  colorPreference: ColorPreference;
  tcLabel: string;
  setBotElo: (elo: number) => void;
  setBlend: (blend: number) => void;
  setColorPreference: (pref: ColorPreference) => void;
  setTcLabel: (label: string) => void;
  botMayResign: boolean;
  setBotMayResign: (mayResign: boolean) => void;
  /** The settings this screen opened with, before a chosen position changed any of them. */
  initial: BotSetupSettings;
  /** The profile-derived ELO default (or the 1500 no-anchor fallback). */
  defaultElo: number;
  /** Resolves every control into a fully-resolved `BotGameSettings`. */
  buildSettings: () => BotGameSettings;
}

/** All data shaping for `SetupScreen`, kept out of the JSX so the component
 * body stays declarative. */
function useSetupScreenState(
  ownerKey: string | null,
  normalizedRating: number | null,
  startPosition: StartPosition | null,
): SetupScreenState {
  // UI DEFAULT ONLY, not a bot-adaptivity signal: this default is
  // user-visible, user-overridable, and fixed for the game once chosen — it
  // is never fed into the bot's own move selection (selectBotMove's ELO
  // stays symmetric and non-adaptive). No harness-table rung correction is
  // applied here either — the ladder value from `resolveDefaultBotElo`
  // passes straight through.
  const defaultElo = resolveDefaultBotElo(normalizedRating);

  // Lazy initializer — read the persisted settings ONCE at first render. The
  // saved ELO wins over the profile default when present (mirrors
  // useMaiaEloDefault's user-override-wins rule).
  const [initial] = useState<BotSetupSettings>(
    () => readSetupSettings(ownerKey) ?? { ...DEFAULT_BOT_SETUP_SETTINGS, botElo: defaultElo },
  );

  const [botElo, setBotElo] = useState(initial.botElo);
  const [blend, setBlend] = useState(initial.blend);
  const [colorPreference, setColorPreference] = useState<ColorPreference>(
    startPosition?.userColor ?? initial.colorPreference,
  );
  const [tcLabel, setTcLabel] = useState(() =>
    labelForSeconds(initial.baseSeconds, initial.incrementSeconds),
  );
  const [botMayResign, setBotMayResign] = useState(
    startPosition === null ? (initial.botMayResign ?? DEFAULT_BOT_MAY_RESIGN) : POSITION_BOT_MAY_RESIGN,
  );

  const buildSettings = useCallback((): BotGameSettings => {
    const preset = findPresetByLabel(tcLabel) ?? findPresetByLabel(DEFAULT_TC_PRESET_LABEL);
    const baseSeconds = preset?.baseSeconds ?? DEFAULT_BOT_SETUP_SETTINGS.baseSeconds;
    const incrementSeconds = preset?.incrementSeconds ?? DEFAULT_BOT_SETUP_SETTINGS.incrementSeconds;

    // An unresolved 'random' preference must NEVER reach `useBotGame` —
    // it is resolved to a concrete color HERE, before `onStart` fires, so the
    // snapshot and the exported PGN always carry the color actually played.
    const userColor: MoverColor =
      colorPreference === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : colorPreference;

    return { botElo, blend, baseSeconds, incrementSeconds, userColor, botMayResign };
  }, [botElo, blend, tcLabel, colorPreference, botMayResign]);

  return {
    botElo,
    blend,
    colorPreference,
    tcLabel,
    setBotElo,
    setBlend,
    setColorPreference,
    setTcLabel,
    botMayResign,
    setBotMayResign,
    initial,
    defaultElo,
    buildSettings,
  };
}

interface TcBucketGroupProps {
  bucket: TimeControlPreset['bucket'];
  activeLabel: string;
  onSelect: (label: string) => void;
}

function TcBucketGroup({ bucket, activeLabel, onSelect }: TcBucketGroupProps): ReactElement {
  const presets = TIME_CONTROL_PRESETS.filter((preset) => preset.bucket === bucket);

  return (
    // Each bucket's label sits inline, left of its chip grid, to keep the
    // Start CTA above the fold.
    <div className="mb-1 flex items-center gap-2">
      {/* whitespace-nowrap: the label column is a fixed 80px, and "Classical"
          at text-sm is close enough to that budget on real device fonts that it
          would otherwise wrap to a second line, pushing this row taller than the
          h-10 chip grid it aligns with. jsdom does no layout, so no test can
          catch that. */}
      <p className="w-20 shrink-0 whitespace-nowrap text-sm text-muted-foreground">
        {TC_BUCKET_LABELS[bucket]}
      </p>
      {/* The track count is DERIVED from the bucket's own preset count,
          not read from a hand-maintained `{ blitz: 'grid-cols-4', ... }` lookup
          whose "matching each bucket's preset count" invariant nothing enforced
          — adding a 5th blitz preset silently wrapped the grid to a second row
          of 1. An inline `gridTemplateColumns` (rather than a `grid-cols-N`
          class) is required because Tailwind cannot generate class names from a
          runtime value; this one cannot drift from TIME_CONTROL_PRESETS. */}
      <div
        className="grid flex-1 gap-1"
        style={{ gridTemplateColumns: `repeat(${presets.length}, minmax(0, 1fr))` }}
      >
        {presets.map((preset) => {
          const isActive = activeLabel === preset.label;
          return (
            <button
              key={preset.label}
              type="button"
              data-testid={tcPresetTestId(bucket, preset.label)}
              aria-pressed={isActive}
              onClick={() => {
                // Re-picking the active preset is not a change.
                if (!isActive) trackFeature('option-change', { target: 'bot-tc', value: preset.label });
                onSelect(preset.label);
              }}
              className={cn(CHIP_BASE_CLASS, isActive ? CHIP_ACTIVE_CLASS : CHIP_INACTIVE_CLASS)}
            >
              {preset.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function SetupScreen({
  ownerKey,
  normalizedRating,
  onStart,
  startPosition = null,
}: SetupScreenProps): ReactElement {
  const state = useSetupScreenState(ownerKey, normalizedRating, startPosition);

  const handleStart = (): void => {
    const settings = state.buildSettings();
    // Persist the UNRESOLVED color PREFERENCE — a returning Random user
    // stays on Random next visit, never pinned to whichever side
    // this game's coin flip drew. The color and the resign switch of a chosen position
    // are not the player's habits, so the remembered ones stay (Phase 293 D-05, D-06).
    const remembered = startPosition === null ? state : state.initial;
    writeSetupSettings(ownerKey, {
      botElo: settings.botElo,
      blend: settings.blend,
      baseSeconds: settings.baseSeconds,
      incrementSeconds: settings.incrementSeconds,
      colorPreference: remembered.colorPreference,
      botMayResign: remembered.botMayResign,
    });
    onStart(settings);
  };

  return (
    // Bottom-nav clearance: the fixed mobile bottom
    // bar is `4rem` + `env(safe-area-inset-bottom)` -> ~64-98px worst case in
    // an installed PWA. Total clearance = 80px (this `pb-20`) + 64px
    // (App.tsx's `<main className="pb-16 sm:pb-0">`) = 144px, comfortably
    // clearing the 98px worst case. These two terms are on TWO DIFFERENT
    // elements (this page root and `<main>`) and therefore add — `pb-20`
    // itself OVERRIDES (not adds to) this root's own `p-4`'s padding-bottom,
    // since Tailwind emits the shorthand before the longhand. This costs zero
    // vertical space above the CTA; the padding is entirely below it.
    <div
      data-testid="setup-screen"
      // The `[&_[data-slot=slider]]:min-h-10` descendant override scopes the
      // ELO/Play-style sliders' hit target to 40px on THIS screen only — the
      // shared `ui/slider.tsx` root's `min-h-11` (44px, app-wide
      // iOS-HIG/Material contract) is left untouched; only this one page takes
      // the deviation, and only because the CTA must clear the fold.
      className="mx-auto flex max-w-md flex-col gap-3 p-4 pb-20 sm:pb-4 [&_[data-slot=slider]]:min-h-10"
    >
      <div data-testid="setup-elo">
        <EloSelector
          value={state.botElo}
          onChange={state.setBotElo}
          defaultElo={state.defaultElo}
          onReset={() => state.setBotElo(state.defaultElo)}
          ladder={MAIA_ELO_LADDER}
        />
      </div>

      <PlayStyleControl blend={state.blend} onChange={state.setBlend} />

      <div data-testid="setup-color">
        <p className="mb-1 text-sm text-muted-foreground">
          Play as{startPosition !== null && ` (${sideToMoveLabel(startPosition.fen)})`}
        </p>
        <div className="grid grid-cols-3 gap-1">
          {COLOR_OPTIONS.map((option) => {
            const isActive = state.colorPreference === option.key;
            return (
              <button
                key={option.key}
                type="button"
                data-testid={`setup-color-${option.key}`}
                aria-pressed={isActive}
                onClick={() => {
                  if (!isActive) trackFeature('option-change', { target: 'bot-color', value: option.key });
                  state.setColorPreference(option.key);
                }}
                className={cn(CHIP_BASE_CLASS, isActive ? CHIP_ACTIVE_CLASS : CHIP_INACTIVE_CLASS)}
              >
                {option.label}
              </button>
            );
          })}
        </div>
      </div>

      <div data-testid="setup-tc">
        <p className="mb-1 text-sm text-muted-foreground">Time control</p>
        {TC_BUCKET_ORDER.map((bucket) => (
          <TcBucketGroup
            key={bucket}
            bucket={bucket}
            activeLabel={state.tcLabel}
            onSelect={state.setTcLabel}
          />
        ))}
      </div>

      <BotResignSwitch checked={state.botMayResign} onChange={state.setBotMayResign} />

      {/* h-12 (48px): the Start CTA is the tallest control on the screen. */}
      <Button
        variant="default"
        data-testid="btn-start-game"
        className="h-12 w-full"
        onClick={handleStart}
      >
        Start
      </Button>
    </div>
  );
}
