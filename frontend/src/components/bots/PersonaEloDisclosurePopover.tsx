/**
 * PersonaEloDisclosurePopover — the measurement-disclosure popover
 * mounted on every persona's detail-surface ELO label.
 * Mirrors `RankedMetricPopover.tsx`'s hover/tap shell (100ms hover-open
 * delay, `PopoverPrimitive` Root/Trigger/Portal/Content, `side="top"
 * sideOffset={4}`, identical animation classes, `text-xs` body — the
 * documented CLAUDE.md popover-body exception).
 *
 * Discloses what the calibrated label means: the bot's rating from games
 * against engines, put on the Lichess scale by the stored games of FlawChess
 * players against the bots (`reports/bots/bot-strength-2026-12-24.md`). It
 * names the scale because most players know their chess.com rating, which is
 * lower. `isLowerLimit` adds what the "+" means. This disclosure surface
 * overrides the general popover-copy-minimalism convention (mirrors the
 * RankedMetricPopover percentile-disclosure precedent).
 *
 * While `PERSONA_CALIBRATION_MEASURED` is false the generated labels are
 * provisional (`--bootstrap` fit: approx_blitz = rung), so the measured
 * claim and the lower-limit line are withheld: asserting a measurement that
 * has not happened is precisely the dishonesty this surface exists to
 * prevent.
 */

import * as React from 'react';
import type { ReactElement } from 'react';
import { Popover as PopoverPrimitive } from 'radix-ui';
import { HelpCircle } from 'lucide-react';

import { PERSONA_CALIBRATION_MEASURED } from '@/generated/personaCalibration';
import { useTrackedPopoverOpen } from '@/hooks/useTrackedOpen';
import { cn } from '@/lib/utils';

const HOVER_OPEN_DELAY_MS = 100;

/** Shared by the trigger's data-testid and the popover-open analytics target so they cannot drift. */
const PERSONA_ELO_DISCLOSURE_TESTID = 'persona-elo-disclosure';

export interface PersonaEloDisclosurePopoverProps {
  /** True when the label is a lower limit ("2400+"); adds the line that says so. */
  isLowerLimit: boolean;
  ariaLabel: string;
}

export function PersonaEloDisclosurePopover({
  isLowerLimit,
  ariaLabel,
}: PersonaEloDisclosurePopoverProps): ReactElement {
  const [open, setOpen] = useTrackedPopoverOpen(PERSONA_ELO_DISCLOSURE_TESTID);
  const hoverTimeout = React.useRef<ReturnType<typeof setTimeout> | null>(null);

  const handleMouseEnter = (): void => {
    hoverTimeout.current = setTimeout(() => setOpen(true), HOVER_OPEN_DELAY_MS);
  };

  const handleMouseLeave = (): void => {
    if (hoverTimeout.current) clearTimeout(hoverTimeout.current);
    setOpen(false);
  };

  return (
    <PopoverPrimitive.Root open={open} onOpenChange={setOpen}>
      <PopoverPrimitive.Trigger asChild>
        <span
          role="button"
          tabIndex={0}
          className="inline-flex items-center text-brand-brown-light/70 hover:text-brand-brown focus:outline-none cursor-pointer"
          aria-label={ariaLabel}
          data-testid={PERSONA_ELO_DISCLOSURE_TESTID}
          onMouseEnter={handleMouseEnter}
          onMouseLeave={handleMouseLeave}
        >
          <HelpCircle className="h-4 w-4" />
        </span>
      </PopoverPrimitive.Trigger>
      <PopoverPrimitive.Portal>
        <PopoverPrimitive.Content
          side="top"
          sideOffset={4}
          onMouseEnter={() => {
            if (hoverTimeout.current) clearTimeout(hoverTimeout.current);
          }}
          onMouseLeave={handleMouseLeave}
          data-testid="persona-elo-disclosure-content"
          className={cn(
            'z-50 max-w-xs rounded-md border-0 outline-none bg-foreground px-3 py-1.5 text-xs text-background',
            'data-[state=open]:animate-in data-[state=open]:fade-in-0 data-[state=open]:zoom-in-95',
            'data-[state=closed]:animate-out data-[state=closed]:fade-out-0 data-[state=closed]:zoom-out-95',
            'data-[side=bottom]:slide-in-from-top-2 data-[side=left]:slide-in-from-right-2',
            'data-[side=right]:slide-in-from-left-2 data-[side=top]:slide-in-from-bottom-2',
          )}
        >
          {PERSONA_CALIBRATION_MEASURED ? (
            <>
              <p>
                An estimate on the Lichess scale, from this bot&apos;s games
                against engines or other bots, and 1,300 games of FlawChess
                players against our bots. At lower levels, chess.com ratings are
                a few hundred points lower.
              </p>
              {isLowerLimit && (
                <p className="mt-1">
                  Players hardly ever score against the strongest bots, so
                  this is a lower limit.
                </p>
              )}
            </>
          ) : (
            <p>
              This ELO is a provisional estimate from the persona&apos;s target
              strength — not yet measured. Calibration games are in progress.
            </p>
          )}
        </PopoverPrimitive.Content>
      </PopoverPrimitive.Portal>
    </PopoverPrimitive.Root>
  );
}
