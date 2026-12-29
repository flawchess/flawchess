/**
 * SparringCoach: the bot's panel in a Sparring game, in the place of its usual bubble. The opponent
 * is the coach here (D-57): it says the last result and the current question, with its buttons.
 *
 * The panel has a fixed height per layout, so the height-fitted board keeps its size while
 * questions come and go. Without buttons the text may use their room. On a short screen the last
 * result shrinks to its mark in front of the question.
 */

import type { ReactElement, ReactNode } from 'react';
import { Check, Minus, X } from 'lucide-react';
import { TrainBotAvatar } from '@/components/train/TrainBotBubble';
import { THREAT_TONE_COLOR } from '@/components/train/threat-check/threatResultStyle';
import type { QuestionNudge } from '@/hooks/useSparringGame';
import { prefersReducedMotion } from '@/lib/confetti';
import type { Persona } from '@/lib/personas/personaRegistry';
import type { CoachNote, CoachTone } from '@/lib/sparringCopy';
import { TRAIN_BUBBLE_BORDER, TRAIN_BUBBLE_NUDGE_BORDER, qualityInk } from '@/lib/theme';
import { cn } from '@/lib/utils';

/** On phones the height holds two results, the question and its buttons, to the pixel. */
const PANEL_HEIGHT_CLASS = 'h-31 short:h-24 trainside:h-40 trainside:short:h-36 lg:h-34 lg:trainside:h-34';

/** Above the board the panel is at least as wide as the board, and uses the screen's width where a
 * short screen makes the board small (285 of 375 px at 375x553), so the text needs fewer rows. */
const PANEL_WIDTH_CLASS =
  'relative left-1/2 w-[min(100vw-1rem,28rem)] min-w-full -translate-x-1/2 trainside:left-0 trainside:w-full trainside:translate-x-0';

const TONE_ICON = { correct: Check, partial: Minus, wrong: X, neutral: Minus } as const;

function toneInk(tone: CoachTone): string | undefined {
  return tone === 'neutral' ? undefined : qualityInk(THREAT_TONE_COLOR[tone]);
}

function NoteMark({ tone }: { tone: CoachTone }): ReactElement {
  const Icon = TONE_ICON[tone];
  // Placed from the baseline: `align-text-bottom` sticks out of the tight rows and stretches them.
  return <Icon className="mr-1 inline size-4 align-[-3px]" aria-hidden="true" />;
}

export interface SparringCoachProps {
  /** The opponent, who speaks. */
  persona: Persona | null;
  /** One line next to `actions` (about 33 characters): the panel has no room for two. */
  prompt: string;
  /** The last results, one row each: two at most, after the critical question. */
  notes?: readonly CoachNote[];
  /** The question's buttons. */
  actions?: ReactNode;
  /** What a short screen, with room for one row above the buttons, shows of the text: the question with
   * the results' marks in front, or the results. */
  shortRow?: 'prompt' | 'notes';
  /** Shakes the box with a golden border, as the drills do (`TrainBotBubble`). */
  nudge?: QuestionNudge;
}

export function SparringCoach({ persona, prompt, notes = [], actions, shortRow = 'prompt', nudge }: SparringCoachProps): ReactElement {
  const hasActions = actions !== undefined;
  const isNudged = nudge?.isActive === true;
  const borderColor = isNudged ? TRAIN_BUBBLE_NUDGE_BORDER : TRAIN_BUBBLE_BORDER;
  return (
    <div className={cn('flex items-center gap-2', PANEL_WIDTH_CLASS)} data-testid="sparring-coach">
      {persona !== null && (
        <TrainBotAvatar persona={persona} className="size-14 shrink-0 text-3xl lg:size-18" />
      )}
      <div
        // A new element per nudge: the class alone would not restart the animation.
        key={nudge?.nonce}
        className={cn(
          'relative flex min-w-0 flex-1 flex-col justify-center gap-1 rounded-2xl border-2 bg-background px-3 py-1.5',
          PANEL_HEIGHT_CLASS,
          isNudged && !prefersReducedMotion() && 'animate-train-bubble-nudge',
        )}
        style={{ borderColor }}
        data-nudge={isNudged ? 'true' : undefined}
        data-testid="sparring-coach-box"
      >
        <div
          aria-hidden="true"
          className="absolute top-1/2 -left-[7px] h-3 w-3 -translate-y-1/2 rotate-45 border-b-2 border-l-2 bg-background"
          style={{ borderColor }}
        />
        <div
          aria-live="polite"
          // A phone's 24px rows do not fit two results and what comes below them. `!`: the phone's
          // text sizes in index.css are unlayered.
          className={cn('text-sm', notes.length > 1 && 'leading-5!')}
          data-testid="sparring-coach-copy"
        >
          {notes.map((note) => (
            <p
              key={note.text}
              className={cn('font-medium', hasActions && shortRow === 'prompt' && 'short:hidden')}
              style={{ color: toneInk(note.tone) }}
              data-testid="sparring-coach-note"
              data-tone={note.tone}
            >
              <NoteMark tone={note.tone} />
              {note.text}
            </p>
          ))}
          <p className={cn(hasActions && shortRow === 'notes' && 'short:hidden')} data-testid="sparring-coach-prompt">
            {hasActions &&
              notes.filter((note) => note.tone !== 'neutral').map((note) => (
                <span key={note.text} className="hidden short:inline" style={{ color: toneInk(note.tone) }}>
                  <NoteMark tone={note.tone} />
                </span>
              ))}
            {prompt}
          </p>
        </div>
        {hasActions && <div className="flex gap-2">{actions}</div>}
      </div>
    </div>
  );
}
