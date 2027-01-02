/**
 * PersonaDetailSurface — the persona detail dialog opened from `PersonaGrid`
 * Shows the persona's avatar, name, DISPLAY-ONLY tilde
 * ELO label + style name, full bio, and reused color/TC chip controls
 * (`SetupScreen`'s exact markup + `CHIP_*` classes) defaulting to the
 * persisted last-used values. Tapping Play resolves those two controls into
 * a fully-pinned `BotGameSettings` (botElo/blend/style/personaId all pinned
 * by the persona, never a separate strength picker) and calls
 * `onStart` exactly once, the SAME entry `SetupScreen`'s Start button calls.
 *
 * Mirrors `GameResultDialog.tsx`'s Dialog shell. Uses the DialogContent
 * default vertical centering on all breakpoints: a `top-[30%] sm:top-1/2`
 * mobile anchor would push this (tall) dialog off the top of small screens.
 */

import { useEffect, useState } from 'react';
import type { ReactElement } from 'react';
import {
  Dialog,
  DialogContent,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog';
import { Button } from '@/components/ui/button';
import {
  CHIP_BASE_CLASS,
  CHIP_ACTIVE_CLASS,
  CHIP_INACTIVE_CLASS,
} from '@/components/bots/chipStyles';
import { placeholderAvatarFor, resolveAvatarSrc } from '@/lib/personas/personaAvatars';
import { personaBotSettings } from '@/lib/personas/personaBotSettings';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { personaRatingIsLowerLimit, type Persona } from '@/lib/personas/personaRegistry';
import {
  readPersonaSetupSettings,
  writePersonaSetupSettings,
  DEFAULT_PERSONA_SETUP_SETTINGS,
  type BotPersonaSetupSettings,
} from '@/lib/personas/botPersonaSetupSettings';
import {
  TIME_CONTROL_PRESETS,
  DEFAULT_TC_PRESET_LABEL,
  findPresetByLabel,
  type TimeControlPreset,
} from '@/lib/botTimeControlPresets';
import { PersonaEloDisclosurePopover } from '@/components/bots/PersonaEloDisclosurePopover';
import type { BotGameSettings } from '@/hooks/useBotGame';
import type { MoverColor } from '@/lib/liveFlaw';
import { DEFAULT_BOT_MAY_RESIGN, POSITION_BOT_MAY_RESIGN } from '@/lib/botDrawGate';
import { sideToMoveLabel, type StartPosition } from '@/lib/playFromHere';
import { BotResignSwitch } from '@/components/bots/BotResignSwitch';
import { trackFeature } from '@/lib/analytics';
import { cn } from '@/lib/utils';

type ColorPreference = BotPersonaSetupSettings['colorPreference'];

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

/** An unfolded foldable in landscape is too low for one column with Play in sight (the Exile
 * theme's quotes make it taller still), so there the dialog is wider and its body has two. */
const SIDE_BY_SIDE_DIALOG_CLASS = 'trainside:max-lg:max-w-2xl trainside:max-lg:px-4';
const BODY_CLASS =
  'grid gap-4 short:gap-1.5 trainside:max-lg:grid-cols-2 trainside:max-lg:gap-x-6';
const BODY_COLUMN_CLASS = 'flex min-w-0 flex-col gap-4 short:gap-1.5';

/** `data-testid` for a color chip, e.g. `persona-color-white`. */
function personaColorTestId(key: ColorPreference): string {
  return `persona-color-${key}`;
}

/** `data-testid` for a TC chip, e.g. `persona-tc-15-10` — `+`/`.` become `-`. */
function personaTcTestId(label: string): string {
  return `persona-tc-${label.replace(/[+.]/g, '-')}`;
}

/** One TC bucket row (Blitz/Rapid/Classical) — mirrors `SetupScreen.tsx`'s
 * `TcBucketGroup` markup + layout verbatim, under this surface's own
 * `persona-tc-*` testid convention. */
function PersonaTcBucketGroup({
  bucket,
  activeLabel,
  onSelect,
}: {
  bucket: TimeControlPreset['bucket'];
  activeLabel: string;
  onSelect: (label: string) => void;
}): ReactElement {
  const presets = TIME_CONTROL_PRESETS.filter((preset) => preset.bucket === bucket);

  return (
    <div className="mb-1 flex items-center gap-2">
      <p className="w-20 shrink-0 whitespace-nowrap text-sm text-muted-foreground">
        {TC_BUCKET_LABELS[bucket]}
      </p>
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
              data-testid={personaTcTestId(preset.label)}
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

/** All data shaping kept out of the JSX so the component body stays
 * declarative, mirroring `SetupScreen.tsx`'s `useSetupScreenState`
 * precedent. Re-seeds from the persisted last-used values every time the
 * surface OPENS (not just on first mount) — a controlled dialog can stay
 * mounted across several open/close cycles for different personas. With a chosen
 * start position, the color and the resign switch come from it instead. */
function usePersonaDetailState(
  ownerKey: string | null,
  open: boolean,
  startPosition: StartPosition | null,
): {
  colorPreference: ColorPreference;
  tcLabel: string;
  setColorPreference: (pref: ColorPreference) => void;
  setTcLabel: (label: string) => void;
  botMayResign: boolean;
  setBotMayResign: (mayResign: boolean) => void;
} {
  const [colorPreference, setColorPreference] = useState<ColorPreference>(
    DEFAULT_PERSONA_SETUP_SETTINGS.colorPreference,
  );
  const [tcLabel, setTcLabel] = useState<string>(DEFAULT_PERSONA_SETUP_SETTINGS.tcLabel);
  const [botMayResign, setBotMayResign] = useState(DEFAULT_BOT_MAY_RESIGN);

  useEffect(() => {
    if (!open) return;
    const saved = readPersonaSetupSettings(ownerKey) ?? DEFAULT_PERSONA_SETUP_SETTINGS;
    setColorPreference(startPosition?.userColor ?? saved.colorPreference);
    setTcLabel(saved.tcLabel);
    setBotMayResign(
      startPosition === null ? (saved.botMayResign ?? DEFAULT_BOT_MAY_RESIGN) : POSITION_BOT_MAY_RESIGN,
    );
  }, [open, ownerKey, startPosition]);

  return { colorPreference, tcLabel, setColorPreference, setTcLabel, botMayResign, setBotMayResign };
}

export interface PersonaDetailSurfaceProps {
  persona: Persona | null;
  ownerKey: string | null;
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onStart: (settings: BotGameSettings) => void;
  /** The chosen position of "Play from here". The caller puts it into the started game. */
  startPosition?: StartPosition | null;
}

export function PersonaDetailSurface({
  persona: registryPersona,
  ownerKey,
  open,
  onOpenChange,
  onStart,
  startPosition = null,
}: PersonaDetailSurfaceProps): ReactElement | null {
  const persona = useThemedPersona(registryPersona);
  const { colorPreference, tcLabel, setColorPreference, setTcLabel, botMayResign, setBotMayResign } =
    usePersonaDetailState(ownerKey, open, startPosition);

  // Hooks above run unconditionally on every render; this early return keeps
  // the JSX below persona-non-null without an outer conditional wrapper.
  if (persona === null) return null;

  const avatar = placeholderAvatarFor(persona);
  const avatarSrc = resolveAvatarSrc(persona);

  const handlePlay = (): void => {
    const preset = findPresetByLabel(tcLabel) ?? findPresetByLabel(DEFAULT_TC_PRESET_LABEL);
    const baseSeconds = preset?.baseSeconds ?? 600;
    const incrementSeconds = preset?.incrementSeconds ?? 0;

    // Mirrors SetupScreen.tsx's buildSettings: an unresolved 'random'
    // preference must never reach `useBotGame`, so it is resolved to a
    // concrete color here, before `onStart` fires.
    const userColor: MoverColor =
      colorPreference === 'random' ? (Math.random() < 0.5 ? 'white' : 'black') : colorPreference;

    // Persist the UNRESOLVED preference, mirroring SetupScreen's own choice.
    // The color and the resign switch of a chosen position are not the player's habits, so
    // only the time control is remembered then (Phase 293 D-05, D-06).
    const remembered =
      startPosition === null
        ? { colorPreference, botMayResign }
        : (readPersonaSetupSettings(ownerKey) ?? DEFAULT_PERSONA_SETUP_SETTINGS);
    writePersonaSetupSettings(ownerKey, { ...remembered, tcLabel });

    onStart({
      ...personaBotSettings(persona),
      userColor,
      baseSeconds,
      incrementSeconds,
      botMayResign,
    });
    onOpenChange(false);
  };

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      {/* On short phones the dialog is taller than the screen: it scrolls, so Play stays reachable. */}
      <DialogContent
        data-testid="persona-detail-surface"
        data-rarity={persona.rarity}
        className={cn(
          'max-h-[calc(100dvh-1rem)] overflow-y-auto short:gap-1.5 short:p-3',
          SIDE_BY_SIDE_DIALOG_CLASS,
        )}
      >
        <DialogHeader className="item-plate">
          <div className="flex items-center gap-3">
            <span
              aria-hidden="true"
              className="flex h-[90px] w-[90px] shrink-0 items-center justify-center overflow-hidden rounded-full text-5xl"
              style={{ backgroundColor: avatar.tint }}
            >
              {avatarSrc !== undefined ? (
                <img src={avatarSrc} alt="" loading="lazy" className="h-full w-full object-cover" />
              ) : (
                avatar.emoji
              )}
            </span>
            <div className="flex flex-col gap-1">
              <DialogTitle className="item-name">{persona.name}</DialogTitle>
              {/* Display-only ELO/style text — never an EloSelector/
                  PlayStyleControl: this surface has no strength picker.
                  The calibrated label pairs with a disclosure popover as
                  supplementary hover/tap detail, never replacing the
                  visible label. */}
              <div className="flex items-center gap-1">
                <p className="item-mod text-sm text-muted-foreground" data-testid="persona-detail-meta">
                  {`${persona.style} · ${persona.calibratedLabel}`}
                </p>
                <PersonaEloDisclosurePopover
                  isLowerLimit={personaRatingIsLowerLimit(persona)}
                  ariaLabel={`About ${persona.name}'s ELO measurement`}
                />
              </div>
            </div>
          </div>
        </DialogHeader>
        <div className={BODY_CLASS}>
          <div className={BODY_COLUMN_CLASS}>
            <p className="text-sm text-foreground" data-testid="persona-detail-bio">
              {persona.bio}
            </p>
            {persona.flavor !== undefined && (
              <p className="flavor-text text-sm italic" data-testid="persona-detail-flavor">
                {persona.flavor}
              </p>
            )}
            {/* The strongest bots are beyond saving. Rarity exists only in the Exile theme. */}
            {persona.rarity === 'unique' && (
              <p className="corrupted text-sm" data-testid="persona-detail-corrupted">
                Corrupted
              </p>
            )}

            <div data-testid="persona-detail-color">
              <p className="mb-1 text-sm text-muted-foreground">
                Play as{startPosition !== null && ` (${sideToMoveLabel(startPosition.fen)})`}
              </p>
              <div className="grid grid-cols-3 gap-1">
                {COLOR_OPTIONS.map((option) => {
                  const isActive = colorPreference === option.key;
                  return (
                    <button
                      key={option.key}
                      type="button"
                      data-testid={personaColorTestId(option.key)}
                      aria-pressed={isActive}
                      onClick={() => {
                        if (!isActive) trackFeature('option-change', { target: 'bot-color', value: option.key });
                        setColorPreference(option.key);
                      }}
                      className={cn(CHIP_BASE_CLASS, isActive ? CHIP_ACTIVE_CLASS : CHIP_INACTIVE_CLASS)}
                    >
                      {option.label}
                    </button>
                  );
                })}
              </div>
            </div>
          </div>

          <div className={BODY_COLUMN_CLASS}>
            <div data-testid="persona-detail-tc">
              <p className="mb-1 text-sm text-muted-foreground">Time control</p>
              {TC_BUCKET_ORDER.map((bucket) => (
                <PersonaTcBucketGroup
                  key={bucket}
                  bucket={bucket}
                  activeLabel={tcLabel}
                  onSelect={setTcLabel}
                />
              ))}
            </div>

            <BotResignSwitch checked={botMayResign} onChange={setBotMayResign} />
          </div>
        </div>

        <Button
          variant="default"
          data-testid="btn-persona-play"
          className="h-12 w-full"
          onClick={handlePlay}
        >
          Play
        </Button>
      </DialogContent>
    </Dialog>
  );
}
