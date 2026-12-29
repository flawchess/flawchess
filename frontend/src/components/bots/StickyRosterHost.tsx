/**
 * StickyRosterHost: keeps the host with its bubble and the names of the playing styles in view while the
 * bot roster scrolls under them, on the bots page and in Sparring's setup. It has to stand right before the
 * `PersonaRoster` in the same `flex-col gap-6` parent, because a sticky element leaves with its parent.
 */

import { useRef } from 'react';
import type { ReactElement, ReactNode, RefObject } from 'react';
import { useIsStuck } from '@/hooks/useIsStuck';
import type { Style } from '@/lib/engine/styleOpeningLines';
import { STYLE_SECTION_ORDER } from '@/lib/personas/personaRegistry';
import { ATTACKER_ACCENT, GRINDER_ACCENT, TRICKSTER_ACCENT, WALL_ACCENT } from '@/lib/theme';
import { cn } from '@/lib/utils';

/** Per-style section-heading accent (the heading text is the style's
 * own display name — "Wall", never "Solid Wall"/"Great Wall"). Mirrors
 * `personaAvatars.ts`'s `PERSONA_STYLE_TINT` exhaustiveness convention. */
const STYLE_ACCENT: Record<Style, string> = {
  Attacker: ATTACKER_ACCENT,
  Trickster: TRICKSTER_ACCENT,
  Grinder: GRINDER_ACCENT,
  Wall: WALL_ACCENT,
};

export interface StickyRosterHostProps {
  /** The host's bubble. Without it only the names of the styles stick. */
  children?: ReactNode;
  /** For a parent that has to know how much of the roster the host covers. */
  hostRef?: RefObject<HTMLDivElement | null>;
}

export function StickyRosterHost({ children, hostRef }: StickyRosterHostProps): ReactElement {
  const ownRef = useRef<HTMLDivElement>(null);
  const ref = hostRef ?? ownRef;
  const isStuck = useIsStuck(ref);
  return (
    <div
      ref={ref}
      // The margins take the padding back, so the page looks the same until the block sticks. The bottom one
      // takes the parent's gap back too: the names stand as close to the cards as the cards to each other.
      className={cn(
        'sticky top-0 z-20 -mx-4 -mt-2 -mb-6 flex flex-col gap-3 px-4 py-2 sm:rounded-b-2xl',
        // Only while it covers cards: over a theme's picture it would be a box.
        isStuck && 'bg-background/80 backdrop-blur-sm',
      )}
      data-stuck={isStuck}
      data-testid="bots-roster-host"
    >
      {children}
      {/* The same columns and gaps as the roster's grid. */}
      <div className="grid grid-cols-4 gap-2" data-testid="bots-persona-header">
        {STYLE_SECTION_ORDER.map((style) => (
          <div
            key={style}
            data-testid={`bots-persona-header-${style.toLowerCase()}`}
            className="text-center text-sm font-semibold tracking-wide"
            style={{ color: STYLE_ACCENT[style] }}
          >
            {style}
          </div>
        ))}
      </div>
    </div>
  );
}
