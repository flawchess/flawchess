/**
 * TrainTeaserCards: two "coming soon" cards on the Train landing, its last row (side by side
 * on desktop, stacked at the bottom on phones). Pure teasers: nothing to tap, so no feature
 * event. A persona announces each one in the same compact bubble as the mode cards' coaches:
 * the face inside the bubble, no name and no tail (owner, 2026-12-06; the named avatar column
 * they started with cost height and made the locked cards louder than the playable ones).
 *
 *  - Threat Check, announced by Spike the Hedgehog, the mode's coach. Shown to beta users too,
 *    though they already play it on its beta tab (owner, 2026-12-06). Not Hilda: she teaches
 *    the intro and the tour and speaks the feedback ask, so she would show twice. Turn this
 *    card into a live mode card, with Spike, in the change that takes Threat Check out of beta
 *    (SEED-261204-z0n).
 *  - A nameless card ("???"), announced by Sly the Coyote: the routine game against a bot
 *    (SEED-261204-eji). Not Tank: he speaks the landing's top bubble. Remove it in the phase
 *    that ships that mode.
 *
 * The look is mysterious on purpose: a lock before each title, a dashed border, a dark vignette
 * and no hover state. Nothing animates. The lines are upright like the mode cards' (owner,
 * 2026-12-06: no italics). Same desktop minimum height as the mode cards.
 */
import type { ReactElement } from 'react';
import { Lock } from 'lucide-react';
import { TRAIN_LANDING_CARD_MIN_H_CLASS, TRAIN_LANDING_CARD_ROW_CLASS } from '@/components/train/landingStyles';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Card } from '@/components/ui/card';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import { TRAIN_TEASER_BORDER_CLASS, TRAIN_TEASER_VIGNETTE_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

const COMING_SOON_LABEL = 'Coming soon';
/** The nameless card's title: the mode has no name yet, and the mystery is the point. */
const NAMELESS_TITLE = '???';

/** The Threat Check card's one-sentence description (owner, 2026-12-06). */
const THREAT_CHECK_LINE =
  "Every move your opponent makes wants something. Soon you'll learn to see it first.";
/** Sly's line hints that the drills lead up to something, without saying what (owner, 2026-12-06). */
const ROUTINE_GAME_LINE =
  "I can't say what it is yet. Only that every drill so far was getting you ready for it.";

/** Spike the Hedgehog. */
const THREAT_CHECK_COACH_ID: PersonaId = 'wall-1000';
/** Sly the Coyote. */
const ROUTINE_GAME_COACH_ID: PersonaId = 'trickster-1600';

function TeaserCard({
  slug,
  title,
  personaId,
  line,
}: {
  slug: 'threat-check' | 'routine';
  title: string;
  personaId: PersonaId;
  line: string;
}): ReactElement {
  return (
    <Card
      as="section"
      className={cn(
        'flex w-full flex-col gap-3 p-4',
        TRAIN_TEASER_BORDER_CLASS,
        TRAIN_TEASER_VIGNETTE_CLASS,
        TRAIN_LANDING_CARD_MIN_H_CLASS,
      )}
      data-testid={`train-teaser-${slug}`}
    >
      <div className="flex items-center justify-between gap-3">
        <span className="flex items-center gap-2 text-sm font-semibold text-muted-foreground">
          <Lock className="size-4" aria-hidden="true" />
          {title}
        </span>
        <span
          className={cn('shrink-0 rounded-full px-2 py-0.5 text-sm text-muted-foreground', TRAIN_TEASER_BORDER_CLASS)}
          data-testid={`train-teaser-coming-soon-${slug}`}
        >
          {COMING_SOON_LABEL}
        </span>
      </div>
      <TrainBotBubble persona={PERSONA_REGISTRY[personaId]} state="prompt" avatarInside>
        <p data-testid={`train-teaser-line-${slug}`}>{line}</p>
      </TrainBotBubble>
    </Card>
  );
}

export function TrainTeaserCards(): ReactElement {
  return (
    <div className={TRAIN_LANDING_CARD_ROW_CLASS} data-testid="train-teaser-cards">
      <TeaserCard
        slug="threat-check"
        title="Threat Check"
        personaId={THREAT_CHECK_COACH_ID}
        line={THREAT_CHECK_LINE}
      />
      <TeaserCard slug="routine" title={NAMELESS_TITLE} personaId={ROUTINE_GAME_COACH_ID} line={ROUTINE_GAME_LINE} />
    </div>
  );
}
