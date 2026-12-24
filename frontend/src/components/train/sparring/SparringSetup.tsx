/** SparringSetup: the coach's welcome and the bot roster, one screen before a Sparring game. */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { PersonaRoster } from '@/components/bots/PersonaRoster';
import { StickyRosterHost } from '@/components/bots/StickyRosterHost';
import { TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { SPARRING_COACH } from '@/components/train/sparring/sparringCoachPersona';
import { SparringSetupDialog } from '@/components/train/sparring/SparringSetupDialog';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { InfoPopover } from '@/components/ui/info-popover';
import { BOARD_ALWAYS_COUNTS_FROM, BOARD_MAX_RATING_DEFICIT } from '@/generated/sparring';
import { useBotPersonaWins } from '@/hooks/useBotPersonaWins';
import type { StartRefusal } from '@/hooks/useSparring';
import type { Persona } from '@/lib/personas/personaRegistry';
import { notRankedReason, rosterCopy } from '@/lib/sparringCopy';
import type { SparringSetup as Setup } from '@/lib/sparringSetupSettings';

const REFUSAL_COPY: Record<StartRefusal, string> = {
  daily_limit:
    "That's all your Sparring for today. Want more? Raise the number of games on the Sparring card, up to three a day.",
  mode_off: 'Sparring is switched off. Turn it on from its card first.',
};

export interface SparringSetupProps {
  ownerKey: string | null;
  /** The rating the leaderboards compare the bots with, or null. */
  playerRating: number | null;
  /** The player has imported games. */
  hasGames: boolean;
  /** No game can be started now. */
  refusal: StartRefusal | null;
  isStarting: boolean;
  startError: string | null;
  onStart: (persona: Persona, setup: Setup) => void;
  onExit: () => void;
}

/** Where the rating comes from: many players know their chess.com number only. */
function RatingInfo(): ReactElement {
  return (
    <InfoPopover ariaLabel="About your estimated rating" testId="sparring-rating-info">
      <div className="max-w-xs space-y-2">
        <p>
          Your Lichess rapid rating, estimated from your imported games. Blitz and chess.com ratings
          are usually lower and get converted.
        </p>
        <p>
          A game counts for the leaderboards if the bot is at most {BOARD_MAX_RATING_DEFICIT} points
          below you. The {BOARD_ALWAYS_COUNTS_FROM}+ bots always count.
        </p>
      </div>
    </InfoPopover>
  );
}

export function SparringSetup({
  ownerKey,
  playerRating,
  hasGames,
  refusal,
  isStarting,
  startError,
  onStart,
  onExit,
}: SparringSetupProps): ReactElement {
  const [persona, setPersona] = useState<Persona | null>(null);
  // Decorative: while loading or after an error every card shows empty stars.
  const { data: winsByPersona } = useBotPersonaWins();
  const host = (
    <TrainBotBubble persona={SPARRING_COACH} state="prompt" avatarSize="large">
      <p data-testid="sparring-setup-copy">
        {refusal === null ? rosterCopy(playerRating, hasGames) : REFUSAL_COPY[refusal]}
        {refusal === null && playerRating !== null && (
          <span className="inline-flex pl-1 align-middle">
            <RatingInfo />
          </span>
        )}
      </p>
    </TrainBotBubble>
  );
  return (
    <div
      className="leaves-side-room mx-auto flex w-full max-w-2xl flex-col gap-6 pb-4"
      data-testid="sparring-setup"
    >
      {refusal === null ? <StickyRosterHost>{host}</StickyRosterHost> : host}
      {refusal === null && (
        <PersonaRoster
          onSelectPersona={setPersona}
          winsByPersona={winsByPersona}
          // Without a rating no bot counts, and fading them all would say nothing.
          mutedNoteFor={(bot) =>
            notRankedReason(bot, playerRating) === 'bot_too_weak' ? 'too weak for the leaderboards' : undefined
          }
        />
      )}
      <Button
        variant="brand-outline"
        className={TRAIN_CTA_BUTTON_CLASS}
        onClick={onExit}
        data-testid="btn-sparring-exit"
      >
        Back
      </Button>
      {refusal === null && persona !== null && (
        <SparringSetupDialog
          persona={persona}
          notRanked={notRankedReason(persona, playerRating)}
          ownerKey={ownerKey}
          isStarting={isStarting}
          error={startError}
          onClose={() => setPersona(null)}
          onStart={(setup) => onStart(persona, setup)}
        />
      )}
    </div>
  );
}
