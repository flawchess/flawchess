/**
 * BlunderCheckLevelStep: the one-time level screen shown before a user's first blunder-check
 * drill when the server says a level is needed (no rated games and no stored level, guests
 * included; D-20). The facepalm score is computed at the mover's rating, so a guess far from the
 * truth would hand out invisible or trivial blunders.
 *
 * Labels only, never Elo numbers (D-17). The host saves the picked level and composes after the
 * save succeeded; this component only collects the choice. Tracks nothing itself (the host sends
 * the option-change event from its confirm handler).
 *
 * Threat Check shows the same step before its first start when no level is stored yet (Phase
 * 282 D-21), and so do the Personalized Puzzles: one level for all three drills, with that mode's
 * lines of copy (`mode`).
 *
 * Bug fix: the puzzles never asked, so a user without rated games who started there got
 * puzzles from 1500-rated players while the copy said "players at your level".
 */

import { useState } from 'react';
import type { ReactElement } from 'react';
import { Button } from '@/components/ui/button';
import { ToggleChipButton } from '@/components/ui/toggle-chip-button';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import type { BlunderCheckLevel, TrainModeKey } from '@/types/train';

interface LevelOption {
  level: BlunderCheckLevel;
  label: string;
}

const LEVEL_OPTIONS: readonly LevelOption[] = [
  { level: 'beginner', label: 'Beginner' },
  { level: 'intermediate', label: 'Intermediate' },
  { level: 'advanced', label: 'Advanced' },
];

/** Back and Start: the Train button height at one fixed width, wider than their labels and
 * narrower than half the form. */
const LEVEL_STEP_BUTTON_CLASS = `${TRAIN_BUTTON_CLASS} w-28`;

interface LevelStepCopy {
  /** What the level sets, under the heading. */
  effect: string;
  /** What the drill is, under the level buttons. */
  drill: readonly string[];
}

/** The modes whose difficulty follows the level. Sparring's is the bot the player picks. */
type LevelMode = Exclude<TrainModeKey, 'sparring'>;

const LEVEL_STEP_COPY: Record<LevelMode, LevelStepCopy> = {
  puzzles: {
    effect:
      'Until your own games are imported, your puzzles come from games of players at this level. You can change it later in the Personalized Puzzles settings.',
    drill: ['Each puzzle is a position from a real game. You find the best move.'],
  },
  blunder_check: {
    effect: 'It sets how hard the blunders are. You can change it later in the Blunder Check settings.',
    drill: [
      'You replay short stretches of real games and call each move before it is played: good or blunder?',
      'Some sequences have no blunder at all.',
    ],
  },
  threat_check: {
    effect: 'It sets how strong the players in your sequences are. You can change it later in the Threat Check settings.',
    drill: [
      'You replay short stretches of real games and, after each opponent move, show what they threaten.',
      'Sometimes they threaten nothing.',
    ],
  },
};

export interface BlunderCheckLevelStepProps {
  /** The drill that asks; chooses the copy. Defaults to Blunder Check. */
  mode?: LevelMode;
  /** The preselected level (Intermediate). */
  initialLevel: BlunderCheckLevel;
  /** The level save (or the settings fetch it needs) is in flight: Start is disabled. */
  saving: boolean;
  /** The last save failed: shows the inline error; Start is the retry. */
  error: boolean;
  onConfirm: (level: BlunderCheckLevel) => void;
  /** Leaves the host without saving (back to the Today card). */
  onBack: () => void;
}

export function BlunderCheckLevelStep({
  mode = 'blunder_check',
  initialLevel,
  saving,
  error,
  onConfirm,
  onBack,
}: BlunderCheckLevelStepProps): ReactElement {
  const [level, setLevel] = useState<BlunderCheckLevel>(initialLevel);
  const copy = LEVEL_STEP_COPY[mode];
  return (
    <div
      className="mx-auto flex w-full max-w-md flex-col gap-4"
      data-testid="blunder-check-level-step"
    >
      <div className="flex flex-col gap-1">
        <h2 className="text-lg font-semibold" data-testid="blunder-check-level-heading">
          Pick your level
        </h2>
        <p className="text-sm text-muted-foreground" data-testid="blunder-check-level-effect">
          {copy.effect}
        </p>
      </div>
      <div className="grid grid-cols-3 gap-2" role="group" aria-label="Level">
        {LEVEL_OPTIONS.map((option) => (
          <ToggleChipButton
            key={option.level}
            active={level === option.level}
            onClick={() => setLevel(option.level)}
            ariaLabel={option.label}
            testId={`btn-blunder-check-level-${option.level}`}
          >
            {option.label}
          </ToggleChipButton>
        ))}
      </div>
      <div className="flex flex-col gap-1 text-sm text-muted-foreground">
        {copy.drill.map((line) => (
          <p key={line}>{line}</p>
        ))}
      </div>
      {error && (
        <p className="text-sm text-muted-foreground" data-testid="blunder-check-level-error">
          Failed to save your level. Something went wrong. Please try again in a moment.
        </p>
      )}
      {/* Left-aligned with the form, Back then Start (owner, 2026-12-21): the primary action
          sits on the right, as in the rules stepper's row that follows this step before a drill. */}
      <div className="flex w-full items-center gap-2">
        <Button
          variant="brand-outline"
          className={LEVEL_STEP_BUTTON_CLASS}
          onClick={onBack}
          data-testid="btn-blunder-check-level-back"
        >
          Back
        </Button>
        <Button
          className={LEVEL_STEP_BUTTON_CLASS}
          disabled={saving}
          onClick={() => onConfirm(level)}
          data-testid="btn-blunder-check-level-start"
        >
          Start
        </Button>
      </div>
    </div>
  );
}
