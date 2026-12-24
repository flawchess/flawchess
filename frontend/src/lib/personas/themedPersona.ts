/**
 * themedPersona: how a bot looks and what it is called in the active app theme.
 *
 * Display only. `PERSONA_REGISTRY` stays the single source for play strength, casting and the
 * name stored with a finished bot game (`toStoreRequest`), so a game record never depends on
 * the theme. First names stay as they are, because the chat lines use them ("Tank here").
 */

import { useTheme, type ThemeId } from '@/lib/appTheme';
import { PERSONA_REGISTRY, type Persona, type PersonaId, type PersonaRarity, type Rung } from './personaRegistry';

interface PersonaSkin {
  /** Name and title. Keep every word within 9 letters: the phone grid's cards are 80px wide. */
  name: string;
  /** One line of flavor text for the detail dialog. */
  flavor: string;
}

/** The stronger the bot, the rarer the drop. */
const RARITY_BY_RUNG: Record<Rung, PersonaRarity> = {
  600: 'normal',
  800: 'normal',
  1000: 'magic',
  1200: 'magic',
  1400: 'rare',
  1500: 'rare',
  1600: 'rare',
  1700: 'rare',
  1800: 'unique',
};

const EXILE_SKINS: Record<PersonaId, PersonaSkin> = {
  'attacker-600': { name: 'Gwen, the Dreaded', flavor: 'The dragon fled first. Then the knights. Then the pond.' },
  'attacker-800': { name: 'Ziggy, the Swarm', flavor: 'One sting is a warning. Nobody ever counted the rest.' },
  'attacker-1000': { name: 'Duke, the Hungry', flavor: 'Threw himself into the void after a stick. Came back with the void.' },
  'attacker-1200': { name: 'Talon, Sky Reaper', flavor: 'The shadow comes first. There is no second.' },
  'attacker-1400': { name: 'Fury, the Unbound', flavor: 'They forged seven chains. She wears them as trophies.' },
  'attacker-1500': { name: 'Knox, Dawnfist', flavor: 'He does not greet the morning. He gives it permission.' },
  'attacker-1600': { name: 'Butch, Siegehorn', flavor: 'No gate has ever asked him to knock twice.' },
  'attacker-1700': { name: 'Finn, Bloodtide', flavor: 'The sea gave him everything but patience.' },
  'attacker-1800': { name: 'Diesel, the Red Ruin', flavor: 'Kingdoms measure their age from the last time he passed.' },
  'trickster-600': { name: 'Coco, the Grinning', flavor: 'The temple had only one rule. She took that, too.' },
  'trickster-800': { name: 'Miko, Star Thief', flavor: 'Count the stars tonight. Count them again tomorrow.' },
  'trickster-1000': { name: 'Slinky, the Unseen', flavor: 'You felt a draft. You are missing a bishop.' },
  'trickster-1200': { name: 'Vix, of Nine Lies', flavor: 'Eight of them were true when she told them.' },
  'trickster-1400': { name: 'Riko, Gravehand', flavor: 'The dead have so much, and complain so little.' },
  'trickster-1500': { name: 'Onyx, the Omen', flavor: 'She crossed the path of fate once. Fate turned around.' },
  'trickster-1600': { name: 'Sly, the Oathless', flavor: 'Swore on his life. It was not his.' },
  'trickster-1700': { name: 'Vlad, Nightfall', flavor: 'He was invited in. That was four kings ago.' },
  'trickster-1800': { name: 'Cackle, Last Laugh', flavor: 'When the final star goes out, something will find it funny.' },
  'grinder-600': { name: 'Bean, the Wheel', flavor: 'It has turned since the first dawn. He is nearly there.' },
  'grinder-800': { name: 'Pip, the Tireless', flavor: 'Carried the mountain away. Is now coming back for the valley.' },
  'grinder-1000': { name: 'Dig, the Deep One', flavor: 'Dug down until there was sky again.' },
  'grinder-1200': { name: 'Otto, Runestone', flavor: 'The same stone, turned over for a thousand years. It has begun to answer.' },
  'grinder-1400': { name: 'Nell, Frostborn', flavor: 'Winter is patient. Winter learned it from her.' },
  'grinder-1500': { name: 'Timber, Oakbane', flavor: 'A forest stood here. He was hungry for one evening.' },
  'grinder-1600': { name: 'Tank, the Iron Oath', flavor: 'The war ended long ago. No one has dared to tell him.' },
  'grinder-1700': { name: 'Gunnar, Longnight', flavor: 'The sun went under the ice. He went to look for it.' },
  'grinder-1800': { name: 'Gus, the Mountain', flavor: 'Many have climbed him. He remembers each of them.' },
  'wall-600': { name: 'Tuck, the Entombed', flavor: 'They sealed the vault with him inside. He had asked them to.' },
  'wall-800': { name: 'Sheldon, Slowdoom', flavor: 'You have all the time in the world. That is how long he needs.' },
  'wall-1000': { name: 'Spike, the Briar', flavor: 'Embrace him, and learn what the last hero learned.' },
  'wall-1200': { name: 'Shelly, the Eternal', flavor: 'Worlds have ended on her back. She did not look up.' },
  'wall-1400': { name: 'Bruno, the Warden', flavor: 'He guards a door. He has never said from which side.' },
  'wall-1500': { name: 'Mira, the Far Eye', flavor: 'She watched the last world end. Now she is watching yours.' },
  'wall-1600': { name: 'Rocco, the Unbroken', flavor: 'The blade shattered. The smith wept. Rocco yawned.' },
  'wall-1700': { name: 'Boris, the Long Sleep', flavor: 'Do not wake him. The last empire did.' },
  'wall-1800': { name: 'Hilda, Still Abyss', flavor: 'The deepest water makes no sound at all.' },
};

const EXILE_AVATARS = import.meta.glob('../../assets/personas-exile/*.webp', {
  eager: true,
  query: '?url',
  import: 'default',
}) as Record<string, string>;

/** Built once, so a themed persona is as stable an object as the registry's own. */
const EXILE_PERSONAS = Object.fromEntries(
  Object.values(PERSONA_REGISTRY).map((persona) => [
    persona.id,
    {
      ...persona,
      ...EXILE_SKINS[persona.id],
      rarity: RARITY_BY_RUNG[persona.rung],
      avatarSrc: EXILE_AVATARS[`../../assets/personas-exile/${persona.id}.webp`],
    },
  ]),
) as Record<PersonaId, Persona>;

export function themedPersona<T extends Persona | null | undefined>(persona: T, theme: ThemeId): T | Persona {
  if (!persona || theme !== 'exile') return persona;
  return EXILE_PERSONAS[persona.id];
}

/** The persona to render: call it where a component shows a bot's name or picture. */
export function useThemedPersona<T extends Persona | null | undefined>(persona: T): T | Persona {
  return themedPersona(persona, useTheme());
}
