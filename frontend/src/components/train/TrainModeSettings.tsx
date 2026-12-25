/**
 * TrainModeSettings: one card per Train mode (Personalized Puzzles, Blunder Check, Threat Check
 * and, since Phase 288, Sparring) on the Train landing (D-08, merged with the launcher rows after
 * Phase 251). On desktop the cards sit two to a row in the landing grid; they stack on phones. The component renders no box of
 * its own: its wrappers are `display: contents`, so the notices and the cards are items of the
 * landing grid (`TrainStartScreen`'s `LandingGrid`).
 *
 * Each card stacks the mode's launcher row (`TrainModeLauncherRow`: name, the count badge, the
 * status line and Start / Resume / Turn on), the mode's coach saying its one-sentence pitch
 * (always visible), and a collapsed "Settings" footer with the summary ("N per session" or
 * "Off"). Opening it reveals the session-size slider, the level picker (see D-17 below), then
 * the rationale and the rules under one "Why and how it works" heading (Phase 251 UAT: the
 * rules are no longer a collapsible). All but the puzzles add a "Rules" entry there
 * that opens the mode's rules stepper on its own page (282 D-26, D-35). The launch notices
 * (`BlunderCheckNotice`, `ThreatCheckNotice`, `SparringNotice`) sit above the cards, one at a
 * time, the newest first. Until the progress has
 * loaded a card shows the mode name in place of the launcher row.
 *
 * The coach (owner, 2026-12-06) is a fixed persona per mode: Hilda the Hippo for the puzzles
 * (she hosts their onboarding too; Riko the Raccoon until 2026-12-21),
 * Bruno the Badger for Blunder Check, Spike the Hedgehog for Threat Check, Onyx the Cat for
 * Sparring. The face sits inside the bubble with no name and no tail
 * (`TrainBotBubble`'s `avatarInside`). The coach is on the card only: the drills keep
 * their randomly drawn hosts, while Onyx also presents Sparring's rules and setup (the chosen bot asks in the game).
 *
 * - D-04: each drill's slider runs from 0 (shown as Off) in steps of 3; Sparring's counts games a
 *   day, 0 to 3 (288 D7).
 * - D-05: the slider of the last active mode stops at its first step above 0 and shows a hint to untick days for a
 *   break; the shared draft also refuses a patch that would set every size to 0.
 * - 282 D-06: there is one level, not one per mode. A user without rated games plays the three
 *   drills at it, so their cards' settings show the same picker over the one stored
 *   `blunder_check_level` (owner, 2026-12-21; the label says it applies to all three). Sparring
 *   has none: the player picks the bot.
 * - D-17: the level picker shows only to users without rated games; the stored level is
 *   preselected (Intermediate while none is stored).
 *
 * Every edit goes through the ONE shared settings draft (`useTrainSettingsDraft`, owned by
 * `TrainStartScreen`) so a size change made in the same burst as a days edit rides one
 * `PUT /train/settings` (T-251-26). The sliders write the draft and track on commit only
 * (WR-03: saves on release, so a drag position in transit never reaches the draft or the PUT);
 * the tracking goes through `useDebouncedTrackFeature` (one `option-change` per adjustment
 * burst, final value).
 */
import { useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { ChevronDown } from 'lucide-react';
import { BlunderCheckNotice } from '@/components/train/BlunderCheckNotice';
import { TRAIN_BUTTON_CLASS } from '@/components/train/buttonStyles';
import { TRAIN_LANDING_CARD_MIN_H_CLASS } from '@/components/train/landingStyles';
import { SparringNotice } from '@/components/train/SparringNotice';
import { sparringRow } from '@/components/train/sparringRow';
import { ThreatCheckNotice } from '@/components/train/ThreatCheckNotice';
import { TrainBotBubble } from '@/components/train/TrainBotBubble';
import { TrainModeLauncherRow } from '@/components/train/TrainModeLauncherRow';
import type { TrainLauncherMode } from '@/components/train/TrainModeLauncherRow';
import { puzzlesRowProgress } from '@/components/train/puzzlesLanding';
import type { PuzzlesLanding } from '@/components/train/puzzlesLanding';
import { useTrainTodayActions } from '@/components/train/trainTodayActions';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Slider } from '@/components/ui/slider';
import { ToggleChipButton } from '@/components/ui/toggle-chip-button';
import { useDebouncedTrackFeature } from '@/hooks/useDebouncedTrackFeature';
import { useTrackedOpen } from '@/hooks/useTrackedOpen';
import { useTrainProgress } from '@/hooks/useTrainProgress';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import type { PersonaId } from '@/lib/personas/personaRegistry';
import { BLUNDER_CHECK_RULES, HILDA_ID } from '@/lib/trainBotCopy';
import { MODE_RULES, SPARRING_RULES, THREAT_CHECK_RULES } from '@/lib/trainRules';
import type { RulesMode } from '@/lib/trainRules';
import type { EditableTrainSettings, TrainSettingsDraftApi } from '@/hooks/useTrainSettingsDraft';
import {
  enumeratedValue,
  trackFeature,
  TRAIN_BLUNDER_CHECK_PER_SESSION_VALUES,
  TRAIN_PUZZLES_PER_SESSION_VALUES,
  TRAIN_SPARRING_GAMES_PER_DAY_VALUES,
  TRAIN_THREAT_CHECK_PER_SESSION_VALUES,
} from '@/lib/analytics';
import { TOUR_SPOTLIGHT_CLASS, TRAIN_NEW_MODE_CARD_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';
import type { BlunderCheckLevel } from '@/types/train';

/** Puzzles per session: 0 (Off) to 30 in steps of 3. The default 6 and the older 3/6/9/12/15
 * presets all sit on this grid, so no stored value needs remapping. The backend's
 * `puzzles_per_session` CHECK stays at 0-50 on purpose: raising the max later is this
 * constant only. */
export const PUZZLES_PER_SESSION_MIN = 0;
export const PUZZLES_PER_SESSION_MAX = 30;
export const PUZZLES_PER_SESSION_STEP = 3;
/** Blunder-check sequences per session: 0 (Off) to 18 in steps of 3. */
export const BLUNDER_CHECK_PER_SESSION_MIN = 0;
export const BLUNDER_CHECK_PER_SESSION_MAX = 18;
export const BLUNDER_CHECK_PER_SESSION_STEP = 3;
/** Threat Check sequences per session: 0 (Off) to 18 in steps of 3 (282 D-06). Mirrors
 * THREAT_CHECK_PER_SESSION_MAX / _STEP in `app/services/train_scheduler.py`. */
export const THREAT_CHECK_PER_SESSION_MIN = 0;
export const THREAT_CHECK_PER_SESSION_MAX = 18;
export const THREAT_CHECK_PER_SESSION_STEP = 3;
/** Sparring games a day: 0 (Off) to 3 (288 D7). Mirrors SPARRING_GAMES_PER_DAY_MAX in
 * `app/schemas/train.py`. */
export const SPARRING_GAMES_PER_DAY_MIN = 0;
export const SPARRING_GAMES_PER_DAY_MAX = 3;
export const SPARRING_GAMES_PER_DAY_STEP = 1;
/** The slider floor of the last active mode: at least one mode must stay on (D-05). Sparring's
 * is one game. */
export const MODE_SIZE_MIN_ACTIVE = 3;
/** The size a launcher row's "Turn on" sets (the product default, 6). */
export const DEFAULT_MODE_SIZE = 6;
/** The size Threat Check's "Turn on" sets: its own default (282 D-02), mirroring
 * DEFAULT_THREAT_CHECK_PER_SESSION in `app/services/train_scheduler.py`. */
export const DEFAULT_THREAT_CHECK_SIZE = 6;
/** The games a day Sparring's "Turn on" sets, mirroring DEFAULT_SPARRING_GAMES_PER_DAY in
 * `app/services/train_scheduler.py`. */
export const DEFAULT_SPARRING_GAMES_PER_DAY = 1;

/** Mirror `CORRECT_RETRY_DAYS` / `FAIL_RETRY_DAYS` in `app/services/train_scheduler.py`. */
const PUZZLE_CORRECT_RETRY_DAYS = 10;
const PUZZLE_FAIL_RETRY_DAYS = 4;

const BREAK_HINT = 'To take a break, untick days in the schedule.';

/** GM Noël Studer, "How to avoid blunders consistently", linked from the Blunder Check card. */
const BLUNDER_CHECK_VIDEO_URL = 'https://www.youtube.com/watch?v=K9vKzNJAp3U';
/** Alessia Santeramo, "My Grandmaster Husband Teaches Me How To Think In Chess": GM Noël Studer
 * trains Alessia to spot threats. It inspired Threat Check and is linked from its card. */
const THREAT_CHECK_VIDEO_URL = 'https://www.youtube.com/watch?v=mYXvzukRaMY';
/** One heading over a mode's rationale paragraph and its rules. */
const RATIONALE_TITLE = 'Why and how it works';
const SETTINGS_TOGGLE_LABEL = 'Settings';
const LEVEL_LABEL = 'Your level (sets the difficulty in all three drills)';
const RULES_BUTTON_LABEL = 'Rules, step by step';

type ModeSlug = 'puzzles' | 'blunder-check' | 'threat-check' | 'sparring';

interface ModeConfig {
  slug: ModeSlug;
  title: string;
  /** The mode's fixed coach on the landing card. */
  coachId: PersonaId;
  /** The one-sentence pitch, in the coach's voice. */
  pitch: string;
  /** Why the training helps, shown under the slider, above the rules (Phase 251 UAT). */
  motivation: ReactNode;
  howItWorks: readonly string[];
  /** The mode whose rules stepper the "Rules" entry opens; the puzzles have none. */
  rulesMode?: RulesMode;
  sizeKey:
    | 'puzzlesPerSession'
    | 'blunderCheckPerSession'
    | 'threatCheckPerSession'
    | 'sparringGamesPerDay';
  /** Over the slider. */
  sizeLabel: string;
  /** The footer's summary of a size above 0. */
  sizeSummary: (size: number) => string;
  sliderTestId: string;
  valueTestId: string;
  thumbLabel: string;
  min: number;
  /** The slider's floor while this is the only active mode (D-05). */
  minActive: number;
  max: number;
  step: number;
}

/** What the three drills share: a size per session. */
const DRILL_SIZE = {
  sizeLabel: 'Per session',
  sizeSummary: (size: number): string => `${size} per session`,
  minActive: MODE_SIZE_MIN_ACTIVE,
};

const PUZZLES_CONFIG: ModeConfig = {
  slug: 'puzzles',
  title: 'Personalized Puzzles',
  // Hilda the Hippo, who also hosts the puzzles' intro and reveal tour.
  coachId: HILDA_ID,
  pitch:
    'I turned the blunders from your games into puzzles. Take your time and find the move you missed.',
  motivation:
    'These puzzles target your personal blind spots, because they come from your own blunders. They are also closer to real games than regular puzzles, because you first have to spot whether there is a tactic at all.',
  howItWorks: [
    'Puzzles come from mistakes and blunders in your imported games.',
    `Solve one correctly and it returns after ${PUZZLE_CORRECT_RETRY_DAYS} days, missed ones after ${PUZZLE_FAIL_RETRY_DAYS}.`,
    'Two correct solves in a row and the puzzle is mastered.',
  ],
  sizeKey: 'puzzlesPerSession',
  sliderTestId: 'filter-puzzles-per-session',
  valueTestId: 'train-puzzles-per-session-value',
  thumbLabel: 'Puzzles per session',
  ...DRILL_SIZE,
  min: PUZZLES_PER_SESSION_MIN,
  max: PUZZLES_PER_SESSION_MAX,
  step: PUZZLES_PER_SESSION_STEP,
};

// Without imported games every puzzle is a blunder from another player near the user's level
// (the foreign filler, app/services/train_foreign.py). The copy above claimed "your games" to
// guests, who now land on Train before importing anything.
const PUZZLES_NO_GAMES_CONFIG: ModeConfig = {
  ...PUZZLES_CONFIG,
  pitch:
    "I turned blunders by players at your level into puzzles. Import your games and I'll turn yours into puzzles too.",
  motivation:
    'Until you import games, these puzzles come from blunders by players at your level. They are closer to real games than regular puzzles, because you first have to spot whether there is a tactic at all. Import your games and the puzzles target your own blind spots.',
  howItWorks: [
    'Puzzles come from blunders by players at your level, and from your own once you import your games.',
    ...PUZZLES_CONFIG.howItWorks.slice(1),
  ],
};

const BLUNDER_CHECK_CONFIG: ModeConfig = {
  slug: 'blunder-check',
  title: 'Blunder Check',
  // Bruno the Badger.
  coachId: 'wall-1400',
  pitch: 'I dug up stretches of real games, yours too if you imported some. Before each move is played, you call it: good or blunder?',
  motivation: (
    <>
      Many games are decided by a blunder, and checking every move before you play it is how
      strong players avoid them (watch GM Noël Studer's{' '}
      <a
        href={BLUNDER_CHECK_VIDEO_URL}
        data-umami-event="outbound-blunder-check-video"
        className="text-primary underline-offset-4 hover:underline"
        target="_blank"
        rel="noopener noreferrer"
        data-testid="train-mode-blunder-check-video-link"
      >
        How to avoid blunders consistently
      </a>
      ). Once you have imported games, about half the sequences come from them, some with your
      actual blunders, so you practise the check in positions you really reach.
    </>
  ),
  howItWorks: BLUNDER_CHECK_RULES,
  rulesMode: 'blunder_check',
  sizeKey: 'blunderCheckPerSession',
  sliderTestId: 'filter-blunder-check-per-session',
  valueTestId: 'train-blunder-check-per-session-value',
  thumbLabel: 'Blunder check sequences per session',
  ...DRILL_SIZE,
  min: BLUNDER_CHECK_PER_SESSION_MIN,
  max: BLUNDER_CHECK_PER_SESSION_MAX,
  step: BLUNDER_CHECK_PER_SESSION_STEP,
};

const THREAT_CHECK_CONFIG: ModeConfig = {
  slug: 'threat-check',
  title: 'Threat Check',
  // Spike the Hedgehog.
  coachId: 'wall-1000',
  pitch:
    'I collected threats that were missed in real games, yours too if you imported some. Can you spot them now?',
  motivation: (
    <>
      Many blunders happen because of missed threats: you play your own idea and neglect your
      opponent's plan. This drill trains you to ask "What is the threat?" after every opponent
      move, until it is automatic. It is inspired by GM Noël Studer training Alessia to spot
      threats (watch{' '}
      <a
        href={THREAT_CHECK_VIDEO_URL}
        data-umami-event="outbound-threat-check-video"
        className="text-primary underline-offset-4 hover:underline"
        target="_blank"
        rel="noopener noreferrer"
        data-testid="train-mode-threat-check-video-link"
      >
        My Grandmaster Husband Teaches Me How To Think In Chess
      </a>
      ). Once you have imported games, about half the sequences end on a threat you missed in them.
    </>
  ),
  howItWorks: THREAT_CHECK_RULES,
  rulesMode: 'threat_check',
  sizeKey: 'threatCheckPerSession',
  sliderTestId: 'filter-threat-check-per-session',
  valueTestId: 'train-threat-check-per-session-value',
  thumbLabel: 'Threat Check sequences per session',
  ...DRILL_SIZE,
  min: THREAT_CHECK_PER_SESSION_MIN,
  max: THREAT_CHECK_PER_SESSION_MAX,
  step: THREAT_CHECK_PER_SESSION_STEP,
};

const SPARRING_CONFIG: ModeConfig = {
  slug: 'sparring',
  title: 'Sparring',
  // Onyx the Cat, who also presents the rules and the setup.
  coachId: 'trickster-1500',
  pitch:
    'I saw this coming: every drill was getting you ready for a real game against one of us, and we ask you the questions while you play.',
  motivation:
    'The drills train one question at a time, on positions from other games. Sparring makes them one routine in a slow game of your own: what is the threat, is this a critical moment, is my move safe? Asked on every move, it becomes a habit you take into your next real game.',
  howItWorks: SPARRING_RULES,
  rulesMode: 'sparring',
  sizeKey: 'sparringGamesPerDay',
  sizeLabel: 'Games a day',
  sizeSummary: (size) => (size === 1 ? '1 game a day' : `${size} games a day`),
  sliderTestId: 'filter-sparring-games-per-day',
  valueTestId: 'train-sparring-games-per-day-value',
  thumbLabel: 'Sparring games a day',
  min: SPARRING_GAMES_PER_DAY_MIN,
  minActive: SPARRING_GAMES_PER_DAY_STEP,
  max: SPARRING_GAMES_PER_DAY_MAX,
  step: SPARRING_GAMES_PER_DAY_STEP,
};

interface LevelOption {
  level: BlunderCheckLevel;
  label: string;
}

const LEVEL_OPTIONS: readonly LevelOption[] = [
  { level: 'beginner', label: 'Beginner' },
  { level: 'intermediate', label: 'Intermediate' },
  { level: 'advanced', label: 'Advanced' },
];

/** The level shown selected while none is stored (matches the one-time level step's default). */
const DEFAULT_LEVEL: BlunderCheckLevel = 'intermediate';

/** Tracks a committed slider value; each mode has its own registered target and value list. */
function useTrackSizeCommit(slug: ModeSlug): (committed: number) => void {
  const track = useDebouncedTrackFeature('option-change');
  return (committed: number): void => {
    if (slug === 'puzzles') {
      const value = enumeratedValue(TRAIN_PUZZLES_PER_SESSION_VALUES, committed);
      if (value !== null) track({ target: 'train-puzzles-per-session', value });
      return;
    }
    if (slug === 'threat-check') {
      const value = enumeratedValue(TRAIN_THREAT_CHECK_PER_SESSION_VALUES, committed);
      if (value !== null) track({ target: 'train-threat-check-per-session', value });
      return;
    }
    if (slug === 'sparring') {
      const value = enumeratedValue(TRAIN_SPARRING_GAMES_PER_DAY_VALUES, committed);
      if (value !== null) track({ target: 'train-sparring-games-per-day', value });
      return;
    }
    const value = enumeratedValue(TRAIN_BLUNDER_CHECK_PER_SESSION_VALUES, committed);
    if (value !== null) track({ target: 'train-blunder-check-per-session', value });
  };
}

interface SizeSliderProps {
  config: ModeConfig;
  /** The draft's value, or null while settings are still loading. */
  size: number | null;
  /** True when every other mode is off, so this is the last active mode (D-05). */
  isLastActive: boolean;
  disabled: boolean;
  onSizeChange: (size: number) => void;
}

function SizeSlider({ config, size, isLastActive, disabled, onSizeChange }: SizeSliderProps): ReactElement {
  const trackCommit = useTrackSizeCommit(config.slug);
  const min = isLastActive ? config.minActive : config.min;
  // WR-03: the drag position lives here and only reaches the shared draft on commit (pointer
  // release or a keyboard step). Writing every onValueChange position into the draft let the
  // 600 ms debounced save persist an intermediate size, and a resize to <= ended windows
  // completes an open blunder-check session irreversibly (D-06). Null while not dragging.
  const [dragValue, setDragValue] = useState<number | null>(null);
  // On a keyboard step Radix fires onValueCommit BEFORE onValueChange, so the commit's reset
  // was overwritten and dragValue stuck at the committed value: the slider then ignored every
  // later outside change of `size` (Turn on left it showing Off). Drop the local position
  // whenever the saved size changes (adjust-state-on-prop-change, no effect needed).
  const [prevSize, setPrevSize] = useState(size);
  if (size !== prevSize) {
    setPrevSize(size);
    setDragValue(null);
  }
  const shownSize = dragValue ?? size;

  return (
    <div className="w-full">
      <div className="flex items-center justify-between text-sm text-muted-foreground">
        <p>{config.sizeLabel}</p>
        {shownSize !== null && (
          <span className="font-medium tabular-nums text-foreground" data-testid={config.valueTestId}>
            {shownSize === 0 ? 'Off' : shownSize}
          </span>
        )}
      </div>
      <Slider
        min={min}
        max={config.max}
        step={config.step}
        value={[shownSize ?? min]}
        onValueChange={(values: number[]) => {
          const next = values[0];
          if (next !== undefined) setDragValue(next);
        }}
        onValueCommit={(values: number[]) => {
          const committed = values[0];
          setDragValue(null);
          if (committed === undefined) return;
          onSizeChange(committed);
          trackCommit(committed);
        }}
        disabled={disabled}
        thumbLabels={[config.thumbLabel]}
        data-testid={config.sliderTestId}
      />
      {isLastActive && (
        <p className="text-sm text-muted-foreground" data-testid={`train-mode-break-hint-${config.slug}`}>
          {BREAK_HINT}
        </p>
      )}
    </div>
  );
}

/**
 * The "Rules" entry under "Why and how it works" (282 D-26): opens the mode's rules stepper, the
 * one a first start shows, on a page of its own (282 D-35). It was a dialog, whose title and
 * padding left the board too little room on a phone. No Umami event: the page has its own URL.
 */
function RulesEntry({ mode }: { mode: RulesMode }): ReactElement {
  const { openRules } = useTrainTodayActions();
  return (
    <Button
      variant="brand-outline"
      className={cn(TRAIN_BUTTON_CLASS, 'self-start')}
      onClick={() => openRules(mode)}
      data-testid={`btn-train-mode-rules-${MODE_RULES[mode].slug}`}
    >
      {RULES_BUTTON_LABEL}
    </Button>
  );
}

/** Why the mode helps and its rules, always shown under the slider (the pitch sits above it). */
function HowItWorks({ config }: { config: ModeConfig }): ReactElement {
  return (
    <div className="flex w-full flex-col gap-2" data-testid={`train-mode-how-${config.slug}`}>
      <h3 className="text-sm font-semibold">{RATIONALE_TITLE}</h3>
      <p className="text-sm text-muted-foreground" data-testid={`train-mode-motivation-${config.slug}`}>
        {config.motivation}
      </p>
      <ul className="list-disc space-y-1 pl-5 text-sm text-muted-foreground">
        {config.howItWorks.map((line) => (
          <li key={line}>{line}</li>
        ))}
      </ul>
      {config.rulesMode !== undefined && <RulesEntry mode={config.rulesMode} />}
    </div>
  );
}

interface LevelPickerProps {
  /** The card the picker sits in: every card shows one, so the test ids carry the mode. */
  slug: ModeSlug;
  /** The draft's stored level (null until chosen), or undefined while settings load. */
  level: BlunderCheckLevel | null | undefined;
  disabled: boolean;
  onLevelChange: (level: BlunderCheckLevel) => void;
}

/** The self-declared level for a user without rated games (D-17); labels only, never Elo. */
function LevelPicker({ slug, level, disabled, onLevelChange }: LevelPickerProps): ReactElement {
  const selected = level ?? DEFAULT_LEVEL;
  return (
    <div className="w-full" data-testid={`train-mode-level-picker-${slug}`}>
      <p className="mb-1 text-sm text-muted-foreground">{LEVEL_LABEL}</p>
      <div className="grid grid-cols-3 gap-1">
        {LEVEL_OPTIONS.map((option) => (
          <ToggleChipButton
            key={option.level}
            active={selected === option.level}
            onClick={() => onLevelChange(option.level)}
            testId={`btn-train-level-${slug}-${option.level}`}
            ariaLabel={option.label}
            disabled={disabled}
          >
            {option.label}
          </ToggleChipButton>
        ))}
      </div>
    </div>
  );
}

interface ModeRowProps {
  config: ModeConfig;
  size: number | null;
  isLastActive: boolean;
  disabled: boolean;
  onSizeChange: (size: number) => void;
  /** Extra controls between the slider and the rationale (the level picker). */
  extra?: ReactNode;
  /** The mode's launcher row, or null while the progress has not loaded (the name shows instead). */
  launcher: ReactNode;
  /** Draws the gold launch border and halo (282 D-38). */
  isNew?: boolean;
  /** Pulses the gold tour spotlight around the card (the puzzles card before the first session). */
  highlight?: boolean;
}

function summaryText(config: ModeConfig, size: number | null): string | null {
  if (size === null) return null;
  return size === 0 ? 'Off' : config.sizeSummary(size);
}

function ModeRow({
  config,
  size,
  isLastActive,
  disabled,
  onSizeChange,
  extra,
  launcher,
  isNew = false,
  highlight = false,
}: ModeRowProps): ReactElement {
  const [open, setOpen] = useTrackedOpen(() =>
    trackFeature('panel-open', { target: `train-mode-settings-${config.slug}` }),
  );
  const summary = summaryText(config, size);
  return (
    // Same desktop minimum as the streak card; the spare height goes above the settings footer.
    // Top-aligned in the landing grid, so opening one card's settings grows that card only.
    <Card
      as="section"
      className={cn(
        'flex w-full min-w-0 flex-col lg:self-start',
        TRAIN_LANDING_CARD_MIN_H_CLASS,
        isNew && TRAIN_NEW_MODE_CARD_CLASS,
        highlight && TOUR_SPOTLIGHT_CLASS,
      )}
      data-testid={`train-mode-settings-${config.slug}`}
    >
      <div className="flex w-full flex-col gap-3 px-4 pt-4">
        {launcher ?? <span className="text-sm font-semibold">{config.title}</span>}
        <TrainBotBubble persona={PERSONA_REGISTRY[config.coachId]} state="prompt" avatarInside>
          <p data-testid={`train-mode-pitch-${config.slug}`}>{config.pitch}</p>
        </TrainBotBubble>
      </div>
      <button
        type="button"
        className="mt-auto flex w-full items-center gap-2 px-4 py-3 text-left text-sm text-muted-foreground transition-colors hover:text-foreground"
        aria-expanded={open}
        data-testid={`btn-train-mode-settings-${config.slug}`}
        onClick={() => setOpen(!open)}
      >
        <span className="flex-1">{summary}</span>
        {SETTINGS_TOGGLE_LABEL}
        <ChevronDown
          className={cn('size-4 shrink-0 transition-transform', open && 'rotate-180')}
          aria-hidden="true"
        />
      </button>
      {open && (
        <div className="flex w-full flex-col gap-4 px-4 pb-4">
          <SizeSlider
            config={config}
            size={size}
            isLastActive={isLastActive}
            disabled={disabled}
            onSizeChange={onSizeChange}
          />
          {extra}
          <HowItWorks config={config} />
        </div>
      )}
    </Card>
  );
}

export interface TrainModeSettingsProps {
  /** The one shared settings draft (`useTrainSettingsDraft`, owned by `TrainStartScreen`). */
  settingsDraft: TrainSettingsDraftApi;
  /** Today's puzzle session as the landing knows it; overrides the server's puzzles estimate. */
  puzzlesLanding?: PuzzlesLanding;
  /** Disables the puzzles Start / Resume (the session is loading, composing or has no puzzles). */
  puzzlesStartDisabled?: boolean;
  /** The puzzles Start / Resume is composing the session: a spinner on the button. */
  puzzlesStarting?: boolean;
  /** The last puzzles Start / Resume failed: an error line under the mode name. */
  puzzlesStartError?: boolean;
  /** Puts the feature-route dot on the puzzles Start / Resume button. */
  showRouteDot?: boolean;
  /** Puts the feature-route dot on the Threat Check Start / Resume button (its own step). */
  showThreatCheckRouteDot?: boolean;
  /** Puts the feature-route dot on the Sparring Start / Resume button (its own step). */
  showSparringRouteDot?: boolean;
  /** A Sparring game is in progress on this device: its button says Resume. */
  hasOpenSparringGame?: boolean;
  /** Called by an off mode's Turn on button; no button renders without it. */
  onTurnOn?: (mode: TrainLauncherMode) => void;
  /** The user has imported games; without them the puzzles card says they come from others. */
  hasGames?: boolean;
  /** Pulses the puzzles card until the first session (Tank's welcome says to start there). */
  highlightPuzzles?: boolean;
}

/** True when `size` is a real 0 (the mode is off); null while settings load. */
function isOff(size: number | null): boolean {
  return size === 0;
}

function sizeOf(draft: EditableTrainSettings | null, config: ModeConfig): number | null {
  return draft === null ? null : draft[config.sizeKey];
}

export function TrainModeSettings({
  settingsDraft,
  puzzlesLanding,
  puzzlesStartDisabled = false,
  puzzlesStarting = false,
  puzzlesStartError = false,
  showRouteDot = false,
  showThreatCheckRouteDot = false,
  showSparringRouteDot = false,
  hasOpenSparringGame = false,
  onTurnOn,
  hasGames = true,
  highlightPuzzles = false,
}: TrainModeSettingsProps): ReactElement {
  const { draft, update, isPending } = settingsDraft;
  const puzzlesConfig = hasGames ? PUZZLES_CONFIG : PUZZLES_NO_GAMES_CONFIG;
  const progress = useTrainProgress();
  const modes = progress.data?.modes;
  // Phase 282 D-30: once one mode is done the day counts; the other rows' counts turn grey.
  const dayComplete = progress.data?.day_complete ?? false;
  // 282 D-38: the pill and the glow live exactly as long as the launch notice, so a dismissal, a
  // size change, a first finished session or the 14 days end all three. New accounts never see them.
  const sparringIsNew = progress.data?.sparring_notice ?? false;
  // One launch at a time (Phase 288): the newest notice hides the ones before it, and their pill
  // and glow with them. They come back once it is dismissed, if their own 14 days are not over.
  const threatCheckIsNew = !sparringIsNew && (progress.data?.threat_check_notice ?? false);
  const disabled = isPending || draft === null;
  const puzzlesSize = sizeOf(draft, PUZZLES_CONFIG);
  const blunderCheckSize = sizeOf(draft, BLUNDER_CHECK_CONFIG);
  const threatCheckSize = sizeOf(draft, THREAT_CHECK_CONFIG);
  const sparringSize = sizeOf(draft, SPARRING_CONFIG);
  const blunderCheckProgress = modes?.blunder_check;
  const activeSizes = [puzzlesSize, blunderCheckSize, threatCheckSize, sparringSize].filter(
    (size) => !isOff(size),
  );
  // While the settings load every size is null, so none counts as the last one.
  const isLastActive = (size: number | null): boolean => !isOff(size) && activeSizes.length === 1;

  const handleLevelChange = (level: BlunderCheckLevel): void => {
    // Compare with the STORED level, not the displayed one: while none is stored
    // Intermediate only looks selected, and tapping it is how the user confirms it.
    if (draft === null || level === draft.blunderCheckLevel) return;
    update({ blunderCheckLevel: level });
    trackFeature('option-change', { target: 'train-blunder-check-level', value: level });
  };

  // One stored level behind all three pickers; hidden once rated games are imported (D-17).
  const levelPicker = (slug: ModeSlug): ReactNode =>
    blunderCheckProgress?.has_rated_games === false ? (
      <LevelPicker
        slug={slug}
        level={draft?.blunderCheckLevel}
        disabled={disabled}
        onLevelChange={handleLevelChange}
      />
    ) : null;

  const puzzlesLauncher = modes && (
    <TrainModeLauncherRow
      mode="puzzles"
      progress={puzzlesRowProgress(modes.puzzles, puzzlesLanding)}
      pointsToday={puzzlesLanding?.pointsToday ?? 0}
      disabled={puzzlesStartDisabled}
      starting={puzzlesStarting}
      startError={puzzlesStartError}
      showRouteDot={showRouteDot}
      onTurnOn={onTurnOn}
      dayComplete={dayComplete}
    />
  );
  const blunderCheckLauncher = modes && (
    <TrainModeLauncherRow
      mode="blunder_check"
      progress={modes.blunder_check}
      pointsToday={modes.blunder_check.points_today}
      // Bug fix (Phase 269 review): while the puzzles Start composes, a blunder-check Start
      // would mount its drill and then the puzzle loop on top when the compose landed.
      disabled={puzzlesStarting}
      onTurnOn={onTurnOn}
      dayComplete={dayComplete}
    />
  );
  const threatCheckLauncher = modes && (
    <TrainModeLauncherRow
      mode="threat_check"
      progress={modes.threat_check}
      pointsToday={modes.threat_check.points_today}
      // As for Blunder Check: no second mode starts while the puzzles Start composes.
      disabled={puzzlesStarting}
      showRouteDot={showThreatCheckRouteDot}
      onTurnOn={onTurnOn}
      dayComplete={dayComplete}
      isNew={threatCheckIsNew}
    />
  );
  const sparringLauncher = modes && (
    <TrainModeLauncherRow
      mode="sparring"
      progress={modes.sparring}
      pointsToday={modes.sparring.points_today}
      // As for the drills: no second mode starts while the puzzles Start composes.
      disabled={puzzlesStarting}
      showRouteDot={showSparringRouteDot}
      onTurnOn={onTurnOn}
      dayComplete={dayComplete}
      isNew={sparringIsNew}
      override={sparringRow(modes.sparring, hasOpenSparringGame)}
    />
  );

  return (
    // `contents`: the notices and the cards are items of the landing grid.
    <div className="contents" data-testid="train-mode-settings">
      <SparringNotice />
      {!sparringIsNew && (
        <>
          <ThreatCheckNotice />
          {!threatCheckIsNew && <BlunderCheckNotice />}
        </>
      )}
      <div className="contents" data-testid="train-mode-cards">
        <ModeRow
          config={puzzlesConfig}
          launcher={puzzlesLauncher}
          size={puzzlesSize}
          isLastActive={isLastActive(puzzlesSize)}
          disabled={disabled}
          onSizeChange={(size) => update({ puzzlesPerSession: size })}
          extra={levelPicker(PUZZLES_CONFIG.slug)}
          highlight={highlightPuzzles && !isOff(puzzlesSize)}
        />
        <ModeRow
          config={BLUNDER_CHECK_CONFIG}
          size={blunderCheckSize}
          isLastActive={isLastActive(blunderCheckSize)}
          disabled={disabled}
          onSizeChange={(size) => update({ blunderCheckPerSession: size })}
          extra={levelPicker(BLUNDER_CHECK_CONFIG.slug)}
          launcher={blunderCheckLauncher}
        />
        <ModeRow
          config={THREAT_CHECK_CONFIG}
          size={threatCheckSize}
          isLastActive={isLastActive(threatCheckSize)}
          disabled={disabled}
          onSizeChange={(size) => update({ threatCheckPerSession: size })}
          extra={levelPicker(THREAT_CHECK_CONFIG.slug)}
          launcher={threatCheckLauncher}
          isNew={threatCheckIsNew}
        />
        <ModeRow
          config={SPARRING_CONFIG}
          size={sparringSize}
          isLastActive={isLastActive(sparringSize)}
          disabled={disabled}
          onSizeChange={(size) => update({ sparringGamesPerDay: size })}
          launcher={sparringLauncher}
          isNew={sparringIsNew}
        />
      </div>
    </div>
  );
}
