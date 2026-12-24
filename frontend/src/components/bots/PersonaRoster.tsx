/**
 * PersonaRoster: the 36 named bots, a column per style and a row per strength (600 on top, 1800
 * at the bottom). The bots page and Sparring's setup share it.
 */

import { useRef } from 'react';
import type { ReactElement } from 'react';
import { PersonaCard } from '@/components/bots/PersonaCard';
import { useIsStuck } from '@/hooks/useIsStuck';
import type { Style } from '@/lib/engine/styleOpeningLines';
import {
  RUNGS,
  STYLE_SECTION_ORDER,
  personasForRung,
  type Persona,
} from '@/lib/personas/personaRegistry';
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

export interface PersonaRosterProps {
  onSelectPersona: (persona: Persona) => void;
  /** Raw win counts per persona id; see `PersonaGridProps.winsByPersona`. */
  winsByPersona?: Record<string, number>;
  /** See `PersonaCardProps.mutedNote`. */
  mutedNoteFor?: (persona: Persona) => string | undefined;
}

/** The playing styles above the columns. They stay at the top of the screen while the cards scroll under them. */
function StyleHeaderRow(): ReactElement {
  const ref = useRef<HTMLDivElement>(null);
  const isStuck = useIsStuck(ref);
  return (
    <div
      ref={ref}
      // The margins take the padding back, so the page looks the same until the row sticks.
      className={cn(
        'sticky top-0 z-20 col-span-4 -mx-4 -my-2 grid grid-cols-4 gap-2 px-4 py-2 sm:rounded-b-2xl',
        // Only while it covers cards: over a theme's picture it would be a box.
        isStuck && 'bg-background/80 backdrop-blur-sm',
      )}
      data-stuck={isStuck}
      data-testid="bots-persona-header"
    >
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
  );
}

export function PersonaRoster({ onSelectPersona, winsByPersona, mutedNoteFor }: PersonaRosterProps): ReactElement {
  return (
    // One grid for the header row and the 9 body rows, so the columns align and the gaps are even.
    <div className="grid grid-cols-4 gap-2">
      <StyleHeaderRow />
      {RUNGS.flatMap((rung) => personasForRung(rung)).map((persona) => (
        <PersonaCard
          key={persona.id}
          persona={persona}
          onSelect={onSelectPersona}
          winsForPersona={winsByPersona?.[persona.id]}
          mutedNote={mutedNoteFor?.(persona)}
        />
      ))}
    </div>
  );
}
