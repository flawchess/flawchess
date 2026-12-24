/**
 * The "Bot may resign" switch of the bot dialog and the custom bot setup. On:
 * the bot gives up a lost game by its own bars (`botResignPolicy`), so a Grinder
 * still plays on. Off: the player always gets to finish the game.
 */
import type { ReactElement } from 'react';

import { Switch } from '@/components/ui/switch';
import { onOff, trackFeature } from '@/lib/analytics';

const BOT_RESIGN_SWITCH_ID = 'bot-may-resign';

export interface BotResignSwitchProps {
  checked: boolean;
  onChange: (mayResign: boolean) => void;
}

export function BotResignSwitch({ checked, onChange }: BotResignSwitchProps): ReactElement {
  return (
    // The label is part of the tap area, 44px high on the phone frame.
    <label
      htmlFor={BOT_RESIGN_SWITCH_ID}
      className="flex min-h-11 cursor-pointer items-center justify-between gap-3 text-sm text-muted-foreground lg:min-h-8 short:-my-1.5"
    >
      Bot may resign a lost game
      <Switch
        id={BOT_RESIGN_SWITCH_ID}
        data-testid="switch-bot-may-resign"
        checked={checked}
        onCheckedChange={(next) => {
          trackFeature('toggle', { target: 'bot-may-resign', value: onOff(next) });
          onChange(next);
        }}
      />
    </label>
  );
}
