/** SparringSetup: the coach's welcome and the bot roster, one screen before a Sparring game. */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { PersonaRoster } from '@/components/bots/PersonaRoster';
import { TRAIN_CTA_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { SPARRING_COACH } from '@/components/train/sparring/sparringCoachPersona';
import { SparringSetupDialog } from '@/components/train/sparring/SparringSetupDialog';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { Button } from '@/components/ui/button';
import { BOARD_MAX_RATING_DEFICIT } from '@/generated/sparring';
import { useBotPersonaWins } from '@/hooks/useBotPersonaWins';
import type { StartRefusal } from '@/hooks/useSparring';
import type { Persona } from '@/lib/personas/personaRegistry';
import type { SparringSetup as Setup } from '@/lib/sparringSetupSettings';

const REFUSAL_COPY: Record<StartRefusal, string> = {
  daily_limit:
    "That's all your Sparring for today. Want more? Raise the number of games on the Sparring card, up to three a day.",
  mode_off: 'Sparring is switched off. Turn it on from its card first.',
};

export interface SparringSetupProps {
  ownerKey: string | null;
  /** No game can be started now. */
  refusal: StartRefusal | null;
  isStarting: boolean;
  startError: string | null;
  onStart: (persona: Persona, setup: Setup) => void;
  onExit: () => void;
}

export function SparringSetup({
  ownerKey,
  refusal,
  isStarting,
  startError,
  onStart,
  onExit,
}: SparringSetupProps): ReactElement {
  const [persona, setPersona] = useState<Persona | null>(null);
  // Decorative: while loading or after an error every card shows empty stars.
  const { data: winsByPersona } = useBotPersonaWins();
  return (
    <div
      className="leaves-side-room mx-auto flex w-full max-w-2xl flex-col gap-6 pb-4"
      data-testid="sparring-setup"
    >
      <TrainBotBubble persona={SPARRING_COACH} state="prompt" avatarSize="large">
        <p data-testid="sparring-setup-copy">
          {refusal === null
            ? `Pick your sparring partner. For the leaderboards, take one at most ${BOARD_MAX_RATING_DEFICIT} points below your own rating.`
            : REFUSAL_COPY[refusal]}
        </p>
      </TrainBotBubble>
      {refusal === null && <PersonaRoster onSelectPersona={setPersona} winsByPersona={winsByPersona} />}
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
