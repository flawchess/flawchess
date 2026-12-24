/**
 * PersonaGrid — the Bots page's default setup view. Renders all 36 personas as a transposed grid: one
 * header row of the 4 style names (`STYLE_SECTION_ORDER`) in their accent
 * colors, then 9 rung rows ascending 600 (top) -> 1800 (bottom)
 * (`RUNGS`/`personasForRung`), 4 `PersonaCard`s per row in style order, no
 * row labels — plus one clearly-visible Custom entry that routes to the
 * unchanged `SetupScreen` rather than duplicating any of its
 * controls here.
 */

import { useRef } from 'react';
import type { ReactElement } from 'react';
import { format } from 'date-fns';
import { PersonaCard } from '@/components/bots/PersonaCard';
import { FeedbackAskBubble } from '@/components/feedback/FeedbackAskBubble';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { InfoPopover } from '@/components/ui/info-popover';
import { useIsStuck } from '@/hooks/useIsStuck';
import { trackFeature } from '@/lib/analytics';
import { rosterHost, ROSTER_HUMAN_LIKE_LINE } from '@/lib/botGameCopy';
import { devClockNow, readDevClockOffsetMinutes } from '@/lib/devClock';
import {
  STYLE_SECTION_ORDER,
  RUNGS,
  personasForRung,
  type Persona,
} from '@/lib/personas/personaRegistry';
import type { Style } from '@/lib/engine/styleOpeningLines';
import { ATTACKER_ACCENT, TRICKSTER_ACCENT, GRINDER_ACCENT, WALL_ACCENT } from '@/lib/theme';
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

export interface PersonaGridProps {
  onSelectPersona: (persona: Persona) => void;
  onSelectCustom: () => void;
  /** Per-persona-id raw win counts, fetched ONCE by `Bots.tsx`
   * (`useBotPersonaWins`) and prop-drilled here — this component never calls
   * `useQuery` itself (single fetch, then prop-drill), which would
   * break its no-`QueryClientProvider` render tests. `undefined`
   * while loading/erroring; each card degrades to its own all-outline
   * zero-state rather than blocking this whole grid. */
  winsByPersona?: Record<string, number>;
  /** Non-null while the milestone feedback ask is active,
   * the user's active days for Hilda's copy. Computed by `Bots.tsx` from its
   * single `useUserProfile()` read and prop-drilled like `winsByPersona`, so
   * this component still calls no query hook; the ask's only hook-bearing child
   * mounts only while active. Omitted/null renders the greeting as before. */
  feedbackAskDays?: number | null;
}

/**
 * BotWelcomeBubble — the roster page's rotating host bubble (`rosterHost`), the same
 * `TrainBotBubble` the /train landing uses. It sits directly on the page, with no card
 * around it.
 *
 * The bubble renders unconditionally, guests included — they are exactly who
 * needs the explanation most. It does not show the player's estimated rating:
 * many players know only their chess.com number, and the bots are labelled on
 * the Lichess scale (the ELO popover of each bot says so).
 *
 * Copy accuracy constraint: 20 of the 36 personas run at `HUMAN_BLEND` (rungs
 * 600-1400), where `selectBotMove` makes exactly ONE Maia policy call and never
 * searches. So the greeting this bubble hosts (and every table in
 * `botGameCopy.ts`) must never claim the bots "calculate" or "think" — it
 * describes human move PREDICTION, which is what all 36 have in common. The
 * style sentence in the popover body stays directional for the same reason:
 * `varianceBonus` and `contempt` only bite on the Light/Deep rungs, while the
 * prior reweighting and opening books tilt every rung.
 *
 * While the milestone feedback ask is active (`feedbackAskDays`
 * non-null) Hilda's `FeedbackAskBubble` takes this slot instead of the host
 * greeting.
 */
function BotWelcomeBubble({ feedbackAskDays }: { feedbackAskDays: number | null }): ReactElement {
  if (feedbackAskDays != null) {
    // Hilda replaces the rotating host, and the inline bot-engine
    // explainer popover is hidden for that stretch (acceptable: eligible users
    // have 5+ active days). Guests are never eligible.
    return (
      <section data-testid="bots-intro" className="space-y-3 text-sm text-muted-foreground">
        <FeedbackAskBubble surface="bots" activeDays={feedbackAskDays} avatarSize="large" />
      </section>
    );
  }
  // Rotation day is computed HERE, in the component, from the dev clock —
  // `rosterHost` is a pure module and never reads a clock itself.
  const today = format(devClockNow(readDevClockOffsetMinutes()), 'yyyy-MM-dd');
  const host = rosterHost({ today });

  return (
    <section data-testid="bots-intro" className="space-y-3 text-sm text-muted-foreground">
      <div data-testid="bots-welcome-bubble">
        <TrainBotBubble persona={host.persona} state="prompt" avatarSize="large">
          {/* The info trigger sits inline at the END of the greeting it
              expands (Train landing pattern). `align-middle` keeps the 16px
              glyph on the text baseline when the sentence wraps. */}
          <p>
            {host.copy} {ROSTER_HUMAN_LIKE_LINE}{' '}
            <span className="inline-flex align-middle">
              <InfoPopover ariaLabel="About the bot opponents" testId="bots-intro-info">
                <div className="max-w-xs space-y-2">
                  {/* Non-technical engine explainer, kept in the register
                      of AnalysisTabs.tsx's FlawChessInfoTooltip: no "Maia", no
                      "MCTS", no "expectimax". It describes what the engine
                      KNOWS (how players at a rating move), never that the
                      bot calculates — 20 of the 36 personas run no search
                      at all. */}
                  <p>
                    These bots are driven by the FlawChess Engine and play like human players, not
                    like weakened engines. Beyond which move is objectively best, it models how real
                    players at a given rating actually move: which moves they find, and which they
                    miss.
                  </p>
                  <p>
                    So a bot never plays perfectly and then throws in a random blunder, the way a
                    dialed-down engine does. Its mistakes look like the ones you meet online.
                  </p>
                  <p>
                    Each style tilts that further: Attackers press, Tricksters play for
                    complications, Grinders trade down and never resign, Walls keep it quiet.
                  </p>
                </div>
              </InfoPopover>
            </span>
          </p>
        </TrainBotBubble>
      </div>
    </section>
  );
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

export function PersonaGrid({
  onSelectPersona,
  onSelectCustom,
  winsByPersona,
  feedbackAskDays,
}: PersonaGridProps): ReactElement {
  return (
    // Bottom-nav clearance (mirrors SetupScreen.tsx's root pb-20 sm:pb-4
    // pattern — this is the Bots page's default setup-phase root).
    <div
      data-testid="bots-persona-grid"
      className="leaves-side-room mx-auto flex max-w-2xl flex-col gap-6 p-4 pb-20 sm:pb-4"
    >
      <BotWelcomeBubble feedbackAskDays={feedbackAskDays ?? null} />

      {/* Single grid-cols-4 container for the header row + all 9 rung body
          rows, so columns align exactly and row/column gaps stay uniform
          (8px) — separate from the outer flex column's gap-6.
          The header spans row 1; RUNGS.flatMap(personasForRung)
          fills the remaining rows rung-major (600 top -> 1800 bottom), no
          row labels. */}
      <div className="grid grid-cols-4 gap-2">
        <StyleHeaderRow />
        {RUNGS.flatMap((rung) => personasForRung(rung)).map((persona) => (
          <PersonaCard
            key={persona.id}
            persona={persona}
            onSelect={onSelectPersona}
            winsForPersona={winsByPersona?.[persona.id]}
          />
        ))}
      </div>

      <Button
        variant="brand-outline"
        data-testid="bots-persona-custom"
        onClick={() => {
          onSelectCustom();
          trackFeature('action', { target: 'custom-setup-open' });
        }}
        className="h-12 w-full"
      >
        Custom
      </Button>
    </div>
  );
}
