/**
 * TrainTeaserCards: two "coming soon" cards under the mode cards on the Train landing. Pure
 * teasers: nothing to tap, so no feature event. A persona announces each one in a speech bubble,
 * laid out like the landing host (avatar with the name below it, bubble with a tail pointing at
 * the avatar), on phones too: the cards have the room, and the name says who is speaking.
 *
 *  - Threat Check, announced by Hilda. Hidden for beta users, who already play it on its beta
 *    tab. Remove this card in the change that takes Threat Check out of beta (SEED-261204-z0n).
 *  - A nameless card ("???"), announced by Sly the Coyote: the routine game against a bot
 *    (SEED-261204-eji). Not Tank: he hosts the landing for every newcomer, so he would show twice.
 *    Remove it in the phase that ships that mode.
 *
 * The look is mysterious on purpose: a lock before each title, a dashed border, a dark vignette
 * and no hover state. Nothing animates. Same desktop minimum height as the mode cards.
 */
import type { ReactElement } from 'react';
import { Lock } from 'lucide-react';
import { TRAIN_LANDING_CARD_MIN_H_CLASS } from '@/components/train/landingStyles';
import { TrainBotAvatar } from '@/components/train/TrainBotBubble';
import { Card } from '@/components/ui/card';
import { useUserProfile } from '@/hooks/useUserProfile';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import { TRAIN_BUBBLE_BORDER, TRAIN_TEASER_BORDER_CLASS, TRAIN_TEASER_VIGNETTE_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

const COMING_SOON_LABEL = 'Coming soon';
/** The nameless card's title: the mode has no name yet, and the mystery is the point. */
const NAMELESS_TITLE = '???';

/** Hilda's line is the Threat Check card's one-sentence description (owner, 2026-12-06). */
const THREAT_CHECK_LINE =
  "Every move your opponent makes wants something. Soon you'll learn to see it first.";
/** Sly's line hints that the drills lead up to something, without saying what (owner, 2026-12-06). */
const ROUTINE_GAME_LINE =
  "I can't say what it is yet. Only that every drill so far was getting you ready for it.";

const HILDA_ID: PersonaId = 'wall-1800';
const SLY_ID: PersonaId = 'trickster-1600';

/** 64px: between the landing host's 96px and the phone's floated 48px, so a phone keeps room
 * for the bubble beside it. */
const TEASER_AVATAR_CLASS = 'size-16 text-2xl';
/** Fixed avatar column, so a long name ("Hilda the Hippo") wraps under the avatar instead of
 * squeezing the bubble on a phone. */
const TEASER_AVATAR_COLUMN_CLASS = 'w-20';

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
  const persona = PERSONA_REGISTRY[personaId];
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
      <div className="flex items-start gap-3">
        <div className={cn('flex shrink-0 flex-col items-center gap-1', TEASER_AVATAR_COLUMN_CLASS)}>
          <TrainBotAvatar persona={persona} className={TEASER_AVATAR_CLASS} />
          <span
            className="text-center text-sm font-medium text-foreground"
            data-testid={`train-teaser-name-${slug}`}
          >
            {persona.name}
          </span>
        </div>
        <div
          className="relative min-w-0 flex-1 rounded-2xl border-2 bg-background px-4 py-3"
          style={{ borderColor: TRAIN_BUBBLE_BORDER }}
        >
          {/* The landing bubble's tail: a rotated square clipped to two borders, pointing at the avatar. */}
          <div
            aria-hidden="true"
            className="absolute -left-[7px] top-4 h-3 w-3 rotate-45 border-b-2 border-l-2 bg-background"
            style={{ borderColor: TRAIN_BUBBLE_BORDER }}
          />
          <p className="text-sm italic" data-testid={`train-teaser-line-${slug}`}>
            {line}
          </p>
        </div>
      </div>
    </Card>
  );
}

export function TrainTeaserCards(): ReactElement {
  const { data: profile } = useUserProfile();
  // Strict: while the profile loads the card stays hidden, so it never flashes in and out for a
  // beta user, who has the real Threat Check tab.
  const showThreatCheck = profile !== undefined && !profile.beta_enabled;
  return (
    <div className="flex w-full flex-col gap-4" data-testid="train-teaser-cards">
      {showThreatCheck && (
        <TeaserCard slug="threat-check" title="Threat Check" personaId={HILDA_ID} line={THREAT_CHECK_LINE} />
      )}
      <TeaserCard slug="routine" title={NAMELESS_TITLE} personaId={SLY_ID} line={ROUTINE_GAME_LINE} />
    </div>
  );
}
