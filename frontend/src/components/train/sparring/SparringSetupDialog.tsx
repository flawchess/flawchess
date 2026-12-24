/**
 * SparringSetupDialog: the settings of one Sparring game against the chosen bot, and its Start.
 * Laid out like the bots page's dialog (`PersonaDetailSurface`), with the checks and the live
 * feedback added and the time controls cut to 10+0 and slower (D6).
 */

import { useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { BotResignSwitch } from '@/components/bots/BotResignSwitch';
import { PersonaEloDisclosurePopover } from '@/components/bots/PersonaEloDisclosurePopover';
import { CHIP_ACTIVE_CLASS, CHIP_BASE_CLASS, CHIP_INACTIVE_CLASS } from '@/components/bots/chipStyles';
import { TrainBotAvatar } from '@/components/train/TrainBotBubble';
import { Alert } from '@/components/ui/alert';
import { Button } from '@/components/ui/button';
import { Dialog, DialogContent, DialogHeader, DialogTitle } from '@/components/ui/dialog';
import { Switch } from '@/components/ui/switch';
import { onOff, trackFeature } from '@/lib/analytics';
import { personaRatingIsLowerLimit, type Persona } from '@/lib/personas/personaRegistry';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { NO_RATING_HINT, TOO_WEAK_WARNING } from '@/lib/sparringCopy';
import type { SparringConfig } from '@/lib/sparringRoutine';
import {
  SPARRING_CHECKS,
  SPARRING_TC_PRESETS,
  activeChecks,
  readSparringSetup,
} from '@/lib/sparringSetupSettings';
import type { ColorPreference, SparringCheck, SparringSetup } from '@/lib/sparringSetupSettings';
import { cn } from '@/lib/utils';
import type { SparringNotRankedReason } from '@/types/sparring';

const LIVE_FEEDBACK_ID = 'sparring-live-feedback';

const COLOR_OPTIONS: ReadonlyArray<{ key: ColorPreference; label: string }> = [
  { key: 'white', label: 'White' },
  { key: 'black', label: 'Black' },
  { key: 'random', label: 'Random' },
];

const CHECK_LABELS: Record<SparringCheck, string> = {
  threat: 'Threats',
  critical: 'Critical',
  blunder: 'Blunders',
};

const CHECK_TARGETS = {
  threat: 'sparring-check-threat',
  critical: 'sparring-check-critical',
  blunder: 'sparring-check-blunder',
} as const;

/** Whether the game counts for the leaderboards, one line beside the checks' label. */
function checksHint(config: SparringConfig, notRanked: SparringNotRankedReason | null): string | undefined {
  // The warning above has said it, and the checks change nothing about it.
  if (notRanked === 'bot_too_weak') return undefined;
  if (notRanked === 'no_rating') return NO_RATING_HINT;
  if (activeChecks(config) === SPARRING_CHECKS.length) return 'All three count for the Score % board.';
  return 'The Score % board needs all three.';
}

function ChipRow({
  label,
  hint,
  columns,
  testId,
  children,
}: {
  label: string;
  hint?: string;
  columns: number;
  testId: string;
  children: ReactNode;
}): ReactElement {
  return (
    <div role="group" aria-label={label} data-testid={testId}>
      <p className="mb-1 flex flex-wrap justify-between gap-x-2 text-sm text-muted-foreground">
        <span>{label}</span>
        {hint !== undefined && <span>{hint}</span>}
      </p>
      <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${columns}, minmax(0, 1fr))` }}>
        {children}
      </div>
    </div>
  );
}

function Chip({
  isActive,
  testId,
  onClick,
  children,
}: {
  isActive: boolean;
  testId: string;
  onClick: () => void;
  children: ReactNode;
}): ReactElement {
  return (
    <button
      type="button"
      data-testid={testId}
      aria-pressed={isActive}
      onClick={onClick}
      className={cn(CHIP_BASE_CLASS, isActive ? CHIP_ACTIVE_CLASS : CHIP_INACTIVE_CLASS)}
    >
      {children}
    </button>
  );
}

export interface SparringSetupDialogProps {
  persona: Persona;
  /** Why a game against this bot does not count for the leaderboards, or null. */
  notRanked: SparringNotRankedReason | null;
  ownerKey: string | null;
  isStarting: boolean;
  /** Why the last start failed, or null. */
  error: string | null;
  onClose: () => void;
  onStart: (setup: SparringSetup) => void;
}

/** Mounted per opening, so it always starts from the last used setup. */
export function SparringSetupDialog({
  persona: registryPersona,
  notRanked,
  ownerKey,
  isStarting,
  error,
  onClose,
  onStart,
}: SparringSetupDialogProps): ReactElement {
  const persona = useThemedPersona(registryPersona);
  const [setup, setSetup] = useState(() => readSparringSetup(ownerKey));
  const { colorPreference, tcLabel, config, botMayResign } = setup;
  const patch = (next: Partial<SparringSetup>): void => setSetup((prev) => ({ ...prev, ...next }));

  const toggleCheck = (check: SparringCheck): void => {
    const next = { ...config, [check]: !config[check] };
    // The last active check stays on: a game without one is a regular bot game.
    if (activeChecks(next) === 0) return;
    trackFeature('toggle', { target: CHECK_TARGETS[check], value: onOff(next[check]) });
    patch({ config: next });
  };

  return (
    <Dialog
      open
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <DialogContent
        data-testid="sparring-setup-dialog"
        className="max-h-[calc(100dvh-1rem)] overflow-y-auto short:gap-1.5 short:p-3"
      >
        <DialogHeader>
          <div className="flex items-center gap-3">
            <TrainBotAvatar persona={persona} className="size-18 shrink-0 text-4xl short:size-14" />
            <div className="flex flex-col gap-1">
              <DialogTitle>{persona.name}</DialogTitle>
              <div className="flex items-center gap-1">
                <p className="text-sm text-muted-foreground" data-testid="sparring-setup-meta">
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

        {notRanked === 'bot_too_weak' && (
          <Alert variant="warning" className="gap-2 px-3 py-1 lg:py-2" data-testid="sparring-setup-too-weak">
            {TOO_WEAK_WARNING}
          </Alert>
        )}

        <ChipRow label="Play as" columns={COLOR_OPTIONS.length} testId="sparring-setup-color">
          {COLOR_OPTIONS.map(({ key, label }) => (
            <Chip
              key={key}
              isActive={colorPreference === key}
              testId={`sparring-color-${key}`}
              onClick={() => {
                if (colorPreference !== key) trackFeature('option-change', { target: 'bot-color', value: key });
                patch({ colorPreference: key });
              }}
            >
              {label}
            </Chip>
          ))}
        </ChipRow>

        <ChipRow label="Time control" columns={SPARRING_TC_PRESETS.length} testId="sparring-setup-tc">
          {SPARRING_TC_PRESETS.map(({ label }) => (
            <Chip
              key={label}
              isActive={tcLabel === label}
              testId={`sparring-tc-${label.replace('+', '-')}`}
              onClick={() => {
                if (tcLabel !== label) trackFeature('option-change', { target: 'bot-tc', value: label });
                patch({ tcLabel: label });
              }}
            >
              {label}
            </Chip>
          ))}
        </ChipRow>

        <ChipRow
          label="Checks"
          hint={checksHint(config, notRanked)}
          columns={SPARRING_CHECKS.length}
          testId="sparring-setup-checks"
        >
          {SPARRING_CHECKS.map((check) => (
            <Chip
              key={check}
              isActive={config[check]}
              testId={`sparring-check-${check}`}
              onClick={() => toggleCheck(check)}
            >
              {CHECK_LABELS[check]}
            </Chip>
          ))}
        </ChipRow>

        <div className="flex flex-col">
          <label
            htmlFor={LIVE_FEEDBACK_ID}
            className="flex min-h-11 cursor-pointer items-center justify-between gap-3 text-sm text-muted-foreground lg:min-h-8 short:-my-1"
          >
            Feedback during the game
            <Switch
              id={LIVE_FEEDBACK_ID}
              data-testid="switch-sparring-live-feedback"
              checked={config.liveFeedback}
              onCheckedChange={(next) => {
                trackFeature('toggle', { target: 'sparring-live-feedback', value: onOff(next) });
                patch({ config: { ...config, liveFeedback: next } });
              }}
            />
          </label>
          <BotResignSwitch checked={botMayResign} onChange={(next) => patch({ botMayResign: next })} />
        </div>

        {error !== null && (
          <p className="text-sm text-muted-foreground" role="alert" data-testid="sparring-start-error">
            {error}
          </p>
        )}
        <Button
          className="h-12 w-full"
          disabled={isStarting}
          onClick={() => onStart(setup)}
          data-testid="btn-sparring-start"
        >
          {isStarting ? 'Starting...' : 'Start'}
        </Button>
      </DialogContent>
    </Dialog>
  );
}
