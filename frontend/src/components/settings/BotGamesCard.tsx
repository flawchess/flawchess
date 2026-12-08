import { useId } from 'react';

import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { LoadError } from '@/components/ui/load-error';
import { Switch } from '@/components/ui/switch';
import { trackEvent } from '@/lib/analytics';
import {
  useSetBotGamesSetting,
  useUserProfile,
  type BotGamesSettingField,
} from '@/hooks/useUserProfile';

const SAVE_ERROR = "Couldn't save this setting. Please try again.";

interface BotGamesSwitchSpec {
  field: BotGamesSettingField;
  label: string;
  helper: string;
  /** Setting id of the legacy `settings-change` event. */
  settingId: 'bot-games-lists' | 'bot-games-statistics';
  testId: string;
}

const SWITCHES: readonly BotGamesSwitchSpec[] = [
  {
    field: 'bot_games_in_lists',
    label: 'Show bot games in the Library',
    helper: 'Games and Flaws tabs.',
    settingId: 'bot-games-lists',
    testId: 'settings-bot-games-lists-switch',
  },
  {
    field: 'bot_games_in_statistics',
    label: 'Include bot games in statistics',
    helper: 'Openings, Endgames and Library Stats. The Endgames Stats tab always uses rated games against humans.',
    settingId: 'bot-games-statistics',
    testId: 'settings-bot-games-statistics-switch',
  },
];

/**
 * The two server-persisted bot-games settings that replaced the Opponent filter
 * (Phase 278). Guests get the card too (D-07): the settings live on their users
 * row and survive a promotion in place. Sends the legacy `settings-change` event
 * like the leaderboard switch, because the profile row is overwritten in place.
 */
export function BotGamesCard() {
  const { data: profile, isError } = useUserProfile();
  const mutation = useSetBotGamesSetting();
  const idPrefix = useId();

  if (isError) {
    return (
      <Card as="section" data-testid="settings-section-bot-games">
        <CardHeader as="h2" size="compact">Bot games</CardHeader>
        <CardBody>
          <LoadError
            resource="your bot games settings"
            variant="inline"
            data-testid="settings-section-bot-games-error"
          />
        </CardBody>
      </Card>
    );
  }
  if (!profile) return null;

  const handleChange = (spec: BotGamesSwitchSpec, next: boolean): void => {
    mutation.mutate({ field: spec.field, value: next });
    trackEvent('settings-change', { setting: spec.settingId, value: next ? 'on' : 'off' });
  };

  return (
    <Card as="section" data-testid="settings-section-bot-games">
      <CardHeader as="h2" size="compact">Bot games</CardHeader>
      <CardBody className="space-y-3">
        {SWITCHES.map((spec) => {
          // While this switch's save is in flight show the requested state.
          const pending = mutation.isPending && mutation.variables?.field === spec.field;
          const checked = pending ? mutation.variables!.value : profile[spec.field];
          return (
            <div key={spec.field} className="space-y-1">
              <div className="flex items-center gap-2">
                <Switch
                  id={`${idPrefix}-${spec.field}`}
                  data-testid={spec.testId}
                  checked={checked}
                  disabled={mutation.isPending}
                  onCheckedChange={(next) => handleChange(spec, next)}
                />
                {/* A real label, so tapping the text toggles the switch too. */}
                <label htmlFor={`${idPrefix}-${spec.field}`} className="text-sm text-foreground cursor-pointer">
                  {spec.label}
                </label>
              </div>
              <p className="text-sm text-muted-foreground">{spec.helper}</p>
            </div>
          );
        })}
        {mutation.isError && (
          <p className="text-sm text-destructive" data-testid="settings-bot-games-error">
            {SAVE_ERROR}
          </p>
        )}
      </CardBody>
    </Card>
  );
}
