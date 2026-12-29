/** The part of a bot game's settings that makes a named bot the opponent it is. */

import type { BotGameSettings } from '@/hooks/useBotGame';
import { BOT_STYLE_BUNDLES } from '@/lib/engine/botStyleBundles';
import type { Persona } from './personaRegistry';

/**
 * Everything that decides how `persona` plays, for the Bots page, Sparring and the calibration
 * (`scripts/persona-match.mjs`) alike, so that none of them can leave a setting out.
 */
export function personaBotSettings(
  persona: Persona,
): Pick<BotGameSettings, 'botElo' | 'blend' | 'style' | 'samplingTemperature' | 'personaId'> {
  return {
    botElo: persona.botElo,
    blend: persona.blend,
    style: BOT_STYLE_BUNDLES[persona.style],
    samplingTemperature: persona.samplingTemperature,
    personaId: persona.id,
  };
}
