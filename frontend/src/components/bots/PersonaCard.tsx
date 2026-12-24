/**
 * PersonaCard — a single tappable persona tile on the Bots page grid. Shows
 * the persona's avatar, name, and the calibrated, tilde-prefixed strength
 * label (`persona.calibratedLabel`) — never a raw unqualified number, and never
 * `~${persona.rung}` (the pre-calibration provisional value; see
 * `personaRegistry.ts`'s calibration-provenance header note).
 *
 * Backstop: the avatar renders `resolveAvatarSrc(persona)`'s portrait when
 * present, otherwise the placeholder (species emoji on the per-style tint), so
 * a persona without art never fails to render an avatar.
 */

import type { CSSProperties, ReactElement } from 'react';
import { Star } from 'lucide-react';
import { trackFeature } from '@/lib/analytics';
import type { Persona } from '@/lib/personas/personaRegistry';
import {
  PERSONA_STYLE_ACCENT,
  placeholderAvatarFor,
  resolveAvatarSrc,
} from '@/lib/personas/personaAvatars';
import { useThemedPersona } from '@/lib/personas/themedPersona';
import { STAR_FILLED, STAR_EMPTY } from '@/lib/theme';
import { cn } from '@/lib/utils';

export interface PersonaCardProps {
  persona: Persona;
  onSelect: (persona: Persona) => void;
  /** This persona's raw win count, fetched ONCE at `Bots.tsx` page
   * level (`useBotPersonaWins`) and prop-drilled down through `PersonaGrid` —
   * never fetched here (keeps this component's bare `render(<PersonaCard/>)`
   * tests working with no `QueryClientProvider`). `undefined` (loading/error/
   * not-yet-fetched) renders identically to `0` — a transient fetch failure
   * must never display a false "0 wins" negative, so both degrade to the same
   * all-outline zero-state. */
  winsForPersona?: number;
  /** Set: the card is muted but still opens. Says why, for the card's `aria-label`. */
  mutedNote?: string;
}

/** Full strength again under the pointer and with keyboard focus, so a muted card reads as usable. */
const MUTED_CLASS = 'opacity-50 pointer-fine:hover:opacity-100 focus-visible:opacity-100';

/** Fixed avatar-circle size (px) — shared by the width/height so the avatar
 * always renders in a perfect circle regardless of Tailwind's responsive
 * grid-column width above it. */
const AVATAR_SIZE_PX = 58;

/** Icon size (px) for each star glyph in the win-stars row. */
const STAR_SIZE_PX = 14;

/** Per-style border + glow: the `.persona-accent-frame` rule in `index.css`
 * reads this custom property (rest + hover brightening live there). */
const ACCENT_CSS_VAR = '--persona-accent';

/** Cap on the number of gold-filled stars — a raw win count above this still
 * renders exactly 3 filled stars, never a 4th star or a "+N" badge this
 * phase. Always exactly `MAX_DISPLAY_STARS` stars render (filled + outline). */
const MAX_DISPLAY_STARS = 3;

/**
 * PersonaStars — a row of exactly `MAX_DISPLAY_STARS` star glyphs: the first
 * `Math.min(wins, MAX_DISPLAY_STARS)` gold-filled (left to right), the
 * remainder grey-outline. `undefined`/`0` both render as all-outline (the
 * loading/error/zero states are deliberately merged — see `winsForPersona`'s
 * doc comment above).
 *
 * The 3 `Star` glyphs are individually `aria-hidden` — the wrapping `<span>`
 * carries the ONE `aria-label` a screen reader should announce for this row,
 * kept deliberately separate from the card button's own persona-identity
 * `aria-label`.
 */
function PersonaStars({ wins }: { wins: number | undefined }): ReactElement {
  const winCount = wins ?? 0;
  // Split into a filled-count and an empty-count that together always sum to
  // exactly MAX_DISPLAY_STARS. Without the Math.min cap, a raw winCount above
  // MAX_DISPLAY_STARS would make emptyCount negative (Array.from clamps a
  // negative length to 0), so the row would render MORE than
  // MAX_DISPLAY_STARS stars total — the cap is load-bearing for keeping every
  // card's row the same fixed height, not just a display nicety.
  const filledCount = Math.min(winCount, MAX_DISPLAY_STARS);
  const emptyCount = MAX_DISPLAY_STARS - filledCount;

  return (
    <span
      className="flex items-center justify-center gap-0.5"
      aria-label={`${winCount} win${winCount === 1 ? '' : 's'}`}
    >
      {Array.from({ length: filledCount }, (_, i) => (
        <Star
          key={`filled-${i}`}
          aria-hidden="true"
          size={STAR_SIZE_PX}
          fill={STAR_FILLED}
          color={STAR_FILLED}
        />
      ))}
      {Array.from({ length: emptyCount }, (_, i) => (
        <Star
          key={`empty-${i}`}
          aria-hidden="true"
          size={STAR_SIZE_PX}
          fill="none"
          color={STAR_EMPTY}
        />
      ))}
    </span>
  );
}

export function PersonaCard({
  persona: registryPersona,
  onSelect,
  winsForPersona,
  mutedNote,
}: PersonaCardProps): ReactElement {
  const persona = useThemedPersona(registryPersona);
  const avatar = placeholderAvatarFor(persona);
  const avatarSrc = resolveAvatarSrc(persona);

  return (
    <button
      type="button"
      data-testid={`bots-persona-card-${persona.id}`}
      data-rarity={persona.rarity}
      aria-label={[`${persona.name}, ${persona.calibratedLabel} ELO`, mutedNote].filter(Boolean).join(', ')}
      onClick={() => {
        onSelect(registryPersona);
        // No persona id or name in the payload, only that a persona was opened.
        trackFeature('action', { target: 'persona-open' });
      }}
      /* Mobile keeps only a hairline horizontal gutter: in the 4-column grid at
         a 360-390px viewport, px-2 would force 2-9 of the persona names
         onto a third line ("Rocco the / Armadillo" would become "Rocco / the /
         Armadillo"). The card is avatar-bound (58px wide) so the horizontal
         padding is invisible around the avatar anyway; only the name row
         would pay for it. Desktop (sm:) uses 8px. */
      /* charcoal-texture (not bg-card) so the tiles sit on the same textured
         surface as the intro Card above the grid — one material for the whole
         page. It is an @layer components rule, so the utility-layer hover
         background below still overrides it on pointer-fine devices. */
      className={cn(
        'charcoal-texture persona-accent-frame flex flex-col items-center gap-1 rounded border px-0.5 py-2 text-center transition-colors sm:px-2 pointer-fine:hover:bg-inactive-bg-hover',
        mutedNote !== undefined && MUTED_CLASS,
      )}
      style={{ [ACCENT_CSS_VAR]: PERSONA_STYLE_ACCENT[persona.style] } as CSSProperties}
    >
      <span
        aria-hidden="true"
        className="flex shrink-0 items-center justify-center overflow-hidden rounded-full text-2xl"
        style={{
          backgroundColor: avatar.tint,
          width: AVATAR_SIZE_PX,
          height: AVATAR_SIZE_PX,
        }}
      >
        {avatarSrc !== undefined ? (
          <img src={avatarSrc} alt="" loading="lazy" className="h-full w-full object-cover" />
        ) : (
          avatar.emoji
        )}
      </span>
      <span className="item-name text-sm font-medium text-foreground">{persona.name}</span>
      <span className="text-sm text-muted-foreground">{persona.calibratedLabel}</span>
      <PersonaStars wins={winsForPersona} />
    </button>
  );
}
