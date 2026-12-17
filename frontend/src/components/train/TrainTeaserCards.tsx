/**
 * TrainTeaserCards: the one "coming soon" card left on the Train landing (Phase 282 D-27: the
 * Threat Check teaser became a live mode card). On desktop it sits beside the Threat Check
 * card; on phones it is the last card, below the schedule. A pure teaser: nothing to tap, so no
 * feature event. A persona announces it in the same compact bubble as the mode cards' coaches:
 * the face inside the bubble, no name and no tail (owner, 2026-12-06; the named avatar column
 * the teasers started with cost height and made the locked cards louder than the playable ones).
 *
 * The nameless card ("???") is announced by Sly the Coyote: the routine game against a bot
 * (SEED-261204-eji). Not Tank: he speaks the landing's top bubble. Remove it in the phase that
 * ships that mode.
 *
 * The look is mysterious on purpose: a lock before the title, a dashed border, a dark vignette
 * and no hover state. Nothing animates. The line is upright like the mode cards' (owner,
 * 2026-12-06: no italics). Same desktop minimum height as the mode cards.
 */
import type { ReactElement } from 'react';
import { Lock } from 'lucide-react';
import { TRAIN_LANDING_CARD_MIN_H_CLASS } from '@/components/train/landingStyles';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Card } from '@/components/ui/card';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import { TRAIN_TEASER_BORDER_CLASS, TRAIN_TEASER_VIGNETTE_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

const COMING_SOON_LABEL = 'Coming soon';
/** The nameless card's title: the mode has no name yet, and the mystery is the point. */
const NAMELESS_TITLE = '???';

/** Sly's line hints that the drills lead up to something, without saying what (owner, 2026-12-06). */
const ROUTINE_GAME_LINE =
  "I can't say what it is yet. Only that every drill so far was getting you ready for it.";

/** Sly the Coyote. */
const ROUTINE_GAME_COACH_ID: PersonaId = 'trickster-1600';

export function TrainTeaserCards(): ReactElement {
  return (
    <Card
      as="section"
      className={cn(
        // Top-aligned beside the Threat Check card, so that card's open settings do not stretch it.
        'flex w-full flex-col gap-3 p-4 lg:self-start',
        TRAIN_TEASER_BORDER_CLASS,
        TRAIN_TEASER_VIGNETTE_CLASS,
        TRAIN_LANDING_CARD_MIN_H_CLASS,
      )}
      data-testid="train-teaser-routine"
    >
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
          <Lock className="size-4" aria-hidden="true" />
          {NAMELESS_TITLE}
        </span>
        <span
          className={cn('shrink-0 rounded-full px-2 py-0.5 text-sm text-muted-foreground', TRAIN_TEASER_BORDER_CLASS)}
          data-testid="train-teaser-coming-soon-routine"
        >
          {COMING_SOON_LABEL}
        </span>
      </div>
      <TrainBotBubble persona={PERSONA_REGISTRY[ROUTINE_GAME_COACH_ID]} state="prompt" avatarInside>
        <p data-testid="train-teaser-line-routine">{ROUTINE_GAME_LINE}</p>
      </TrainBotBubble>
    </Card>
  );
}
