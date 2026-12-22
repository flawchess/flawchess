import type { ReactElement, ReactNode } from 'react';
import { MoveUpRight } from 'lucide-react';
import { BOARD_CONTROL_ICONS } from '@/components/board/BoardControls';
import { BotGamesCard } from '@/components/settings/BotGamesCard';
import { LeaderboardPrivacyCard } from '@/components/settings/LeaderboardPrivacyCard';
import { ThemeCard } from '@/components/settings/ThemeCard';
import { useUserProfile } from '@/hooks/useUserProfile';
import { Button } from '@/components/ui/button';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { onOff, trackEvent, trackFeature } from '@/lib/analytics';
import {
  ARROW_COUNT_OPTIONS,
  DEFAULT_BOARD_ARROWS,
  DEFAULT_FC_ARROWS,
  DEFAULT_SF_ARROWS,
  DEFAULT_LINES,
  LINE_COUNT_OPTIONS,
  resetAllSettings,
  setBoardArrow,
  setCountSetting,
  setEngineToggle,
  setJumpOwnMovesOnly,
  useBoardArrowSettings,
  useEngineDisplaySettings,
  useEngineToggles,
  useJumpOwnMovesOnly,
  type BoardArrowId,
  type CountSettingId,
  type EngineToggleId,
  type SettingId,
} from '@/lib/engineSettings';
import { DEFAULT_THEME_ID, useTheme } from '@/lib/appTheme';
import { setMuted, useMuted } from '@/lib/sounds';
import { ANALYSIS_THREAT_ARROW, NEXT_MOVE_ARROW, TAC_MISSED } from '@/lib/theme';

/** Umami `setting` value for the sound switch; typed so the event vocabulary stays in SettingId. */
const SOUND_SETTING_ID: SettingId = 'sound';
const JUMP_SETTING_ID: SettingId = 'jumpOwnMoves';
const ZERO_ARROWS_HELPER = "0 arrows hides this engine's arrows, the card stays.";

interface CountToggleGroupProps {
  id: CountSettingId;
  label: string;
  value: number;
  options: readonly number[];
  testId: string;
}

/** One single-select row of count buttons. Writes on every real change. */
function CountToggleGroup({ id, label, value, options, testId }: CountToggleGroupProps) {
  const handleChange = (next: string): void => {
    // Radix single-select emits '' when the active item is re-tapped: keep the
    // current value and fire nothing (no write, no Umami event).
    if (next === '') return;
    const parsed = Number(next);
    if (parsed === value) return;
    setCountSetting(id, parsed);
    trackEvent('settings-change', { setting: id, value: String(parsed) });
  };

  return (
    <div>
      <p className="mb-1 text-sm text-foreground">{label}</p>
      <ToggleGroup
        type="single"
        value={String(value)}
        onValueChange={handleChange}
        variant="outline"
        size="sm"
        className="w-full"
        aria-label={label}
        data-testid={testId}
      >
        {options.map((option) => (
          <ToggleGroupItem
            key={option}
            value={String(option)}
            data-testid={`${testId}-${option}`}
            className="flex-1 min-h-11 lg:min-h-0 text-sm"
          >
            {option}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  );
}

interface EngineSectionProps {
  testId: string;
  title: string;
  linesHelper: string;
  linesId: CountSettingId;
  arrowsId: CountSettingId;
  lines: number;
  arrows: number;
  groupPrefix: string;
  /** Optional first row (the engine's on/off switch). */
  toggle?: ReactNode;
}

function EngineSection({
  testId,
  title,
  linesHelper,
  linesId,
  arrowsId,
  lines,
  arrows,
  groupPrefix,
  toggle,
}: EngineSectionProps) {
  return (
    <Card as="section" data-testid={testId}>
      <CardHeader as="h2" size="compact">{title}</CardHeader>
      <CardBody className="space-y-3">
        {toggle}
        <CountToggleGroup
          id={linesId}
          label="Lines"
          value={lines}
          options={LINE_COUNT_OPTIONS}
          testId={`${groupPrefix}-lines`}
        />
        <p className="text-sm text-muted-foreground">{linesHelper}</p>
        <CountToggleGroup
          id={arrowsId}
          label="Arrows"
          value={arrows}
          options={ARROW_COUNT_OPTIONS}
          testId={`${groupPrefix}-arrows`}
        />
        <p className="text-sm text-muted-foreground">{ZERO_ARROWS_HELPER}</p>
      </CardBody>
    </Card>
  );
}

/** Umami `toggle` target per engine switch: the names the old card-header switches sent. */
const ENGINE_TOGGLE_TARGETS = {
  stockfish: 'engine-stockfish',
  maia: 'engine-maia',
  flawChess: 'engine-flawchess',
} as const satisfies Record<EngineToggleId, string>;

interface EngineSwitchRowProps {
  engine: EngineToggleId;
  testId: string;
  ariaLabel: string;
  description: string;
}

/**
 * An engine on/off switch. They moved here from the analysis board's Stockfish strip header and
 * the Maia and FlawChess card headers, which were dropped to give the tabs their height
 * (Phase 267 UAT). Same store and the same Umami `toggle` events as the old header switches, so
 * the history continues. Not part of Reset: the engine switches are left alone by
 * `resetAllSettings`.
 */
function EngineSwitchRow({ engine, testId, ariaLabel, description }: EngineSwitchRowProps): ReactElement {
  const checked = useEngineToggles()[engine];
  const handleChange = (on: boolean): void => {
    setEngineToggle(engine, on);
    trackFeature('toggle', { target: ENGINE_TOGGLE_TARGETS[engine], value: onOff(on) });
  };
  return (
    <div className="flex items-center gap-2">
      <Switch data-testid={testId} aria-label={ariaLabel} checked={checked} onCheckedChange={handleChange} />
      <p className="text-sm text-muted-foreground">{description}</p>
    </div>
  );
}

interface BoardArrowRowProps {
  id: BoardArrowId;
  testId: string;
  label: string;
  description: string;
  /** The arrow's color on the board, for the small arrow icon beside the label. */
  color: string;
}

/**
 * One of the analysis board's arrow switches: a switch, the arrow's name with an
 * icon in its board color, and what the arrow points to. Panel settings, so they are part
 * of Reset.
 */
function BoardArrowRow({ id, testId, label, description, color }: BoardArrowRowProps): ReactElement {
  const checked = useBoardArrowSettings()[id];
  const handleChange = (on: boolean): void => {
    setBoardArrow(id, on);
    trackEvent('settings-change', { setting: id, value: on ? 'on' : 'off' });
  };
  return (
    <div className="flex items-start gap-2">
      <Switch data-testid={testId} aria-label={label} checked={checked} onCheckedChange={handleChange} />
      <div className="min-w-0">
        <p className="text-sm text-foreground">
          <MoveUpRight className="inline size-4 align-text-bottom" style={{ color }} aria-hidden="true" /> {label}
        </p>
        <p className="text-sm text-muted-foreground">{description}</p>
      </div>
    </div>
  );
}

/** The one settings panel, rendered by the desktop settings dialog and the mobile settings sheet. */
const FastForwardIcon = BOARD_CONTROL_ICONS.fastForward;

export function SettingsPanel() {
  const muted = useMuted();
  const theme = useTheme();
  const { fcLines, fcArrows, sfLines, sfArrows } = useEngineDisplaySettings();
  const jumpOwnMovesOnly = useJumpOwnMovesOnly();
  const boardArrows = useBoardArrowSettings();
  // The threat arrows are a debugging view for admins (Phase 282 D-50): hidden, not disabled,
  // for everyone else, and the server refuses them too.
  const isAdmin = useUserProfile().data?.is_superuser === true;

  const isAtDefaults =
    !muted &&
    theme === DEFAULT_THEME_ID &&
    !jumpOwnMovesOnly &&
    boardArrows.nextMoveArrow === DEFAULT_BOARD_ARROWS.nextMoveArrow &&
    boardArrows.bestMoveArrow === DEFAULT_BOARD_ARROWS.bestMoveArrow &&
    // A beta tester may have switched them on before D-50: a hidden switch must not light up Reset.
    (!isAdmin || boardArrows.threatArrows === DEFAULT_BOARD_ARROWS.threatArrows) &&
    fcLines === DEFAULT_LINES &&
    sfLines === DEFAULT_LINES &&
    fcArrows === DEFAULT_FC_ARROWS &&
    sfArrows === DEFAULT_SF_ARROWS;

  const handleSoundChange = (on: boolean): void => {
    setMuted(!on);
    trackEvent('settings-change', { setting: SOUND_SETTING_ID, value: on ? 'on' : 'off' });
  };

  const handleJumpChange = (on: boolean): void => {
    setJumpOwnMovesOnly(on);
    trackEvent('settings-change', { setting: JUMP_SETTING_ID, value: on ? 'on' : 'off' });
  };

  const handleReset = (): void => {
    resetAllSettings();
    trackEvent('settings-reset');
  };

  return (
    <div data-testid="settings-panel" className="space-y-4">
      <ThemeCard />

      <Card as="section" data-testid="settings-section-sound">
        <CardHeader as="h2" size="compact">Sound</CardHeader>
        <CardBody className="flex items-center gap-2">
          <Switch
            data-testid="settings-sound-switch"
            aria-label="Sound effects"
            checked={!muted}
            onCheckedChange={handleSoundChange}
          />
          <p className="text-sm text-muted-foreground">Move and game sounds on every board.</p>
        </CardBody>
      </Card>

      <Card as="section" data-testid="settings-section-board">
        <CardHeader as="h2" size="compact">Board</CardHeader>
        <CardBody className="space-y-3">
          <BoardArrowRow
            id="nextMoveArrow"
            testId="settings-next-move-arrow-switch"
            label="Next move arrow"
            description="A white arrow on the analysis board for the move that was played next in the game."
            color={NEXT_MOVE_ARROW}
          />
          <BoardArrowRow
            id="bestMoveArrow"
            testId="settings-best-move-arrow-switch"
            label="Best move arrow"
            description="A green arrow on the analysis board for the move that should have been played, shown on an inaccuracy, mistake or blunder."
            color={TAC_MISSED}
          />
          {isAdmin && (
            <BoardArrowRow
              id="threatArrows"
              testId="settings-threat-arrows-switch"
              label="Threat arrows"
              description="Red arrows on the analysis board for what the side that just moved threatens if the other side passes."
              color={ANALYSIS_THREAT_ARROW}
            />
          )}
        </CardBody>
      </Card>

      <EngineSection
        testId="settings-section-stockfish"
        title="Stockfish"
        linesHelper="More lines means a shallower search for each line."
        linesId="sfLines"
        arrowsId="sfArrows"
        lines={sfLines}
        arrows={sfArrows}
        groupPrefix="settings-sf"
        toggle={
          <EngineSwitchRow
            engine="stockfish"
            testId="settings-stockfish-switch"
            ariaLabel="Stockfish on the analysis board"
            description="Stockfish lines, arrows and eval bar on the analysis board."
          />
        }
      />

      <Card as="section" data-testid="settings-section-maia">
        <CardHeader as="h2" size="compact">Maia</CardHeader>
        <CardBody>
          <EngineSwitchRow
            engine="maia"
            testId="settings-maia-switch"
            ariaLabel="Maia on the analysis board"
            description="Human move predictions (the Maia chart) on the analysis board."
          />
        </CardBody>
      </Card>

      <EngineSection
        testId="settings-section-flawchess"
        title="FlawChess engine"
        linesHelper="Shows up to this many lines. In forcing positions the engine may find fewer candidate moves."
        linesId="fcLines"
        arrowsId="fcArrows"
        lines={fcLines}
        arrows={fcArrows}
        groupPrefix="settings-fc"
        toggle={
          <EngineSwitchRow
            engine="flawChess"
            testId="settings-flawchess-switch"
            ariaLabel="FlawChess engine on the analysis board"
            description="FlawChess engine lines and arrows on the analysis board."
          />
        }
      />

      <Card as="section" data-testid="settings-section-jump">
        <CardHeader as="h2" size="compact">Fast forward</CardHeader>
        <CardBody className="flex items-center gap-2">
          <Switch
            data-testid="settings-jump-own-moves-switch"
            aria-label="Fast forward to your own moves only"
            checked={jumpOwnMovesOnly}
            onCheckedChange={handleJumpChange}
          />
          <p className="text-sm text-muted-foreground">
            <FastForwardIcon className="inline size-4 align-text-bottom" aria-hidden="true" /> Fast forward on
            the analysis board stops only at your own key moments, not your opponent's.
          </p>
        </CardBody>
      </Card>

      {/* Server-persisted choices, deliberately outside isAtDefaults and
          Reset, which only cover localStorage display preferences. The
          privacy card hides itself for guests; the bot games card does not. */}
      <BotGamesCard />
      <LeaderboardPrivacyCard />

      <Button
        type="button"
        variant="brand-outline"
        onClick={handleReset}
        disabled={isAtDefaults}
        data-testid="btn-settings-reset"
      >
        Reset to defaults
      </Button>
    </div>
  );
}
