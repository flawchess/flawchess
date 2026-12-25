// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { toStoreRequest } from '@/hooks/useStoreBotGame';
import { THEME_IDS } from '@/lib/appTheme';
import { resolveAvatarSrc } from '../personaAvatars';
import { PERSONA_REGISTRY } from '../personaRegistry';
import { themedPersona } from '../themedPersona';

const PERSONAS = Object.values(PERSONA_REGISTRY);
/** The phone grid's cards are about 80px wide, so a longer word would stick out. */
const MAX_WORD_LETTERS = 9;

describe('themedPersona', () => {
  it('returns the registry persona itself in every theme but Exile and FlawChess Valley', () => {
    for (const theme of THEME_IDS.filter((id) => id !== 'exile' && id !== 'flawchess-valley')) {
      expect(PERSONAS.every((p) => themedPersona(p, theme) === p)).toBe(true);
    }
  });

  it('gives every bot its own Exile name, portrait and flavor line, and nothing else', () => {
    const themed = PERSONAS.map((p) => themedPersona(p, 'exile'));
    expect(new Set(themed.map((p) => p.name)).size).toBe(PERSONAS.length);
    expect(new Set(themed.map(resolveAvatarSrc)).size).toBe(PERSONAS.length);
    themed.forEach((skin, i) => {
      const original = PERSONAS[i]!;
      expect(resolveAvatarSrc(skin)).toContain('personas-exile');
      expect(skin.flavor).toBeTruthy();
      expect({ ...skin, name: original.name, avatarSrc: undefined, flavor: undefined, rarity: undefined }).toEqual(original);
      // The chat lines introduce the bots by first name ("Tank here").
      const { name } = skin;
      expect(name.split(',')[0]).toBe(original.name.split(' ')[0]);
      expect(Math.max(...name.split(/[ ,]+/).map((word) => word.length)), name).toBeLessThanOrEqual(MAX_WORD_LETTERS);
    });
  });

  it('says where every bot lives in FlawChess Valley, and changes nothing else', () => {
    const themed = PERSONAS.map((p) => themedPersona(p, 'flawchess-valley'));
    expect(new Set(themed.map((p) => p.flavor)).size).toBe(PERSONAS.length);
    themed.forEach((skin, i) => expect({ ...skin, flavor: undefined }).toEqual({ ...PERSONAS[i]!, flavor: undefined }));
    expect(themedPersona(PERSONAS[0], 'flawchess-valley')).toBe(themed[0]);
  });

  it('ranks the bots as loot by strength', () => {
    const rarityAt = (rung: number) =>
      new Set(PERSONAS.filter((p) => p.rung === rung).map((p) => themedPersona(p, 'exile').rarity));
    expect([600, 800, 1000, 1200, 1400, 1500, 1600, 1700, 1800].map((rung) => [...rarityAt(rung)])).toEqual([
      ['normal'], ['normal'], ['magic'], ['magic'], ['rare'], ['rare'], ['rare'], ['rare'], ['unique'],
    ]);
  });

  it('returns a stable object, and passes a missing persona through', () => {
    const tank = PERSONA_REGISTRY['grinder-1600'];
    expect(themedPersona(tank, 'exile')).toBe(themedPersona(tank, 'exile'));
    expect(themedPersona(null, 'exile')).toBeNull();
    expect(themedPersona(undefined, 'exile')).toBeUndefined();
  });
});

describe('stored bot games', () => {
  it('keep the registry name, whatever the theme', () => {
    localStorage.setItem('flawchess_settings_theme', 'exile');
    const request = toStoreRequest({
      gameUuid: 'u',
      pgn: '',
      settings: {
        botElo: 1500,
        blend: 0,
        userColor: 'white',
        baseSeconds: 600,
        incrementSeconds: 0,
        personaId: 'grinder-1600',
      },
    } as Parameters<typeof toStoreRequest>[0]);
    expect(request.persona_name).toBe('Tank the Ox');
    localStorage.clear();
  });
});
