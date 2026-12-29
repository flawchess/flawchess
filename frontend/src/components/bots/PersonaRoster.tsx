/**
 * PersonaRoster: the 36 named bots, a column per style and a row per strength (600 on top, 1800
 * at the bottom). The bots page and Sparring's setup share it. The names of the styles are in the
 * `StickyRosterHost` above it.
 */

import { Fragment } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { PersonaCard } from '@/components/bots/PersonaCard';
import { RUNGS, personasForRung, type Persona, type Rung } from '@/lib/personas/personaRegistry';

export interface PersonaRosterProps {
  onSelectPersona: (persona: Persona) => void;
  /** Raw win counts per persona id; see `PersonaGridProps.winsByPersona`. */
  winsByPersona?: Record<string, number>;
  /** See `PersonaCardProps.mutedNote`. */
  mutedNoteFor?: (persona: Persona) => string | undefined;
  /** A line above each row: Sparring's belts. */
  rowHeaderFor?: (rung: Rung) => ReactNode;
}

export function PersonaRoster({
  onSelectPersona,
  winsByPersona,
  mutedNoteFor,
  rowHeaderFor,
}: PersonaRosterProps): ReactElement {
  return (
    <div className="grid grid-cols-4 gap-2">
      {RUNGS.map((rung) => (
        <Fragment key={rung}>
          {rowHeaderFor !== undefined && <div className="col-span-4 not-first:mt-3">{rowHeaderFor(rung)}</div>}
          {personasForRung(rung).map((persona) => (
            <PersonaCard
              key={persona.id}
              persona={persona}
              onSelect={onSelectPersona}
              winsForPersona={winsByPersona?.[persona.id]}
              mutedNote={mutedNoteFor?.(persona)}
            />
          ))}
        </Fragment>
      ))}
    </div>
  );
}
