/**
 * personaRegistry.ts unit tests.
 *
 * Structural + identity invariants over the 36-slot persona registry —
 * mirrors `botStyleBundles.test.ts`'s cross-entry data-shape assertion
 * style. Also encodes the invariant that every persona slot is a total
 * function to a playable opponent (botElo in ladder, blend in
 * {HUMAN,LIGHT,DEEP,UPPER_DEEP,GRINDER_UPPER_DEEP}, style === a BOT_STYLE_BUNDLES singleton by reference).
 */

import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import { describe, it, expect } from 'vitest';
import {
  GRINDER_UPPER_DEEP_BLEND,
  PERSONA_REGISTRY,
  RUNG_BLEND,
  STYLE_SECTION_ORDER,
  UPPER_DEEP_BLEND,
  personasForSection,
  personaForId,
  personaCalibratedElo,
  personaRatingIsLowerLimit,
  type Persona,
  type PersonaId,
  type Rung,
  type Temperament,
} from '../personaRegistry';
import { personaBotSettings } from '../personaBotSettings';
import { BOT_STYLE_BUNDLES, ATTACKER_STYLE, TRICKSTER_STYLE, GRINDER_STYLE, WALL_STYLE } from '@/lib/engine/botStyleBundles';
import type { Style } from '@/lib/engine/styleOpeningLines';
import { HUMAN_BLEND, LIGHT_BLEND, DEEP_BLEND } from '@/lib/playStyle';
import { MAIA_ELO_LADDER } from '@/lib/maiaEncoding';

const ALL_STYLES: Style[] = ['Attacker', 'Trickster', 'Grinder', 'Wall'];
const ALL_RUNGS: Rung[] = [600, 800, 1000, 1200, 1400, 1500, 1600, 1700, 1800];
const STYLE_SINGLETONS: Record<Style, unknown> = {
  Attacker: ATTACKER_STYLE,
  Trickster: TRICKSTER_STYLE,
  Grinder: GRINDER_STYLE,
  Wall: WALL_STYLE,
};

/** The measurements behind the labels, with the settings the bots were measured with. */
const measuredCalibration = JSON.parse(
  readFileSync(resolve(process.cwd(), '../reports/data/persona-calibration.json'), 'utf8'),
) as { personas: Record<PersonaId, { blend: number }> };

describe('PERSONA_REGISTRY', () => {
  it('has exactly 36 keys', () => {
    expect(Object.keys(PERSONA_REGISTRY)).toHaveLength(36);
  });

  it('grouping by style yields exactly 9 personas per style for all 4 styles', () => {
    for (const style of ALL_STYLES) {
      const forStyle = Object.values(PERSONA_REGISTRY).filter((p) => p.style === style);
      expect(forStyle, style).toHaveLength(9);
    }
  });

  it('every PersonaId key matches its persona\'s derived id, and all 36 ids are distinct', () => {
    const ids = new Set<string>();
    for (const [key, persona] of Object.entries(PERSONA_REGISTRY)) {
      expect(persona.id).toBe(key);
      expect(persona.id).toBe(`${persona.style.toLowerCase()}-${persona.rung}`);
      ids.add(persona.id);
    }
    expect(ids.size).toBe(36);
  });

  describe('RUNG_BLEND', () => {
    it('600/800/1000/1200/1400 map to HUMAN_BLEND', () => {
      expect(RUNG_BLEND[600]).toBe(HUMAN_BLEND);
      expect(RUNG_BLEND[800]).toBe(HUMAN_BLEND);
      expect(RUNG_BLEND[1000]).toBe(HUMAN_BLEND);
      expect(RUNG_BLEND[1200]).toBe(HUMAN_BLEND);
      expect(RUNG_BLEND[1400]).toBe(HUMAN_BLEND);
    });

    it('1700 maps to UPPER_DEEP_BLEND, sharper than the DEEP_BLEND of 1800', () => {
      expect(RUNG_BLEND[1700]).toBe(UPPER_DEEP_BLEND);
      expect(RUNG_BLEND[1800]).toBe(DEEP_BLEND);
      expect(UPPER_DEEP_BLEND).toBeGreaterThan(DEEP_BLEND);
    });

    it('1600 is defined and equals LIGHT_BLEND or DEEP_BLEND', () => {
      expect(RUNG_BLEND[1600]).toBeDefined();
      expect([LIGHT_BLEND, DEEP_BLEND]).toContain(RUNG_BLEND[1600]);
    });

    it('every Rung resolves to a defined blend', () => {
      for (const rung of ALL_RUNGS) {
        expect(RUNG_BLEND[rung]).toBeDefined();
      }
    });
  });

  it('every persona.botElo is a member of MAIA_ELO_LADDER (retargeted, no longer === rung)', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(MAIA_ELO_LADDER, persona.id).toContain(persona.botElo);
    }
  });

  it('every persona resolves BOT_STYLE_BUNDLES[persona.style] by reference identity, never a clone', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      const resolved = BOT_STYLE_BUNDLES[persona.style];
      expect(resolved, persona.id).toBe(STYLE_SINGLETONS[persona.style]);
    }
  });

  it('every persona.blend is a named one, and only three bots play with one of the row below the top', () => {
    const named = [HUMAN_BLEND, LIGHT_BLEND, DEEP_BLEND, UPPER_DEEP_BLEND, GRINDER_UPPER_DEEP_BLEND];
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(named, persona.id).toContain(persona.blend);
    }
    const withBlend = (blend: number) =>
      Object.values(PERSONA_REGISTRY).filter((p) => p.blend === blend).map((p) => p.id).sort();
    expect(withBlend(UPPER_DEEP_BLEND)).toEqual(['attacker-1700', 'trickster-1700']);
    expect(withBlend(GRINDER_UPPER_DEEP_BLEND)).toEqual(['grinder-1700']);
  });

  it('every persona plays with the blend its label was measured with', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(persona.blend, persona.id).toBe(measuredCalibration.personas[persona.id].blend);
    }
  });

  it('every persona.name and persona.bio is a non-empty trimmed string', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(persona.name.trim().length, `${persona.id} name`).toBeGreaterThan(0);
      expect(persona.name).toBe(persona.name.trim());
      expect(persona.bio.trim().length, `${persona.id} bio`).toBeGreaterThan(0);
      expect(persona.bio).toBe(persona.bio.trim());
    }
  });

  it('the 36 names are distinct, already by the first name', () => {
    const firstNames = Object.values(PERSONA_REGISTRY).map((p) => p.name.split(' ')[0]);
    expect(new Set(firstNames).size).toBe(36);
  });

  it('the 36 species values are distinct', () => {
    const species = Object.values(PERSONA_REGISTRY).map((p) => p.species);
    expect(new Set(species).size).toBe(36);
  });

  it('every persona.avatarEmoji is a non-empty string', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(persona.avatarEmoji.length, persona.id).toBeGreaterThan(0);
    }
  });

  it('no persona ships an avatarSrc yet (placeholders only)', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(persona.avatarSrc, persona.id).toBeUndefined();
    }
  });
});

// The Train bot-casting temperament axis.
describe('temperament', () => {
  const ALL_TEMPERAMENTS: Temperament[] = ['stern', 'friendly', 'smart'];

  it('every persona carries a valid temperament', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(ALL_TEMPERAMENTS, persona.id).toContain(persona.temperament);
    }
  });

  it('each of the three temperament pools is non-empty', () => {
    for (const temperament of ALL_TEMPERAMENTS) {
      const pool = Object.values(PERSONA_REGISTRY).filter((p) => p.temperament === temperament);
      expect(pool.length, temperament).toBeGreaterThan(0);
    }
  });

  it('the 36 entries split 11 stern / 11 smart / 14 friendly (reviewed tables)', () => {
    const counts: Record<Temperament, number> = { stern: 0, smart: 0, friendly: 0 };
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      counts[persona.temperament] += 1;
    }
    expect(counts).toEqual({ stern: 11, smart: 11, friendly: 14 });
  });

  it("wall-1800 (Hilda, the fixed teacher) is 'smart'", () => {
    const persona = personaForId('wall-1800' as PersonaId);
    expect(persona?.temperament).toBe('smart');
  });

  it("grinder-1600 (Tank, the intro-step-1 host) is 'stern'", () => {
    const persona = personaForId('grinder-1600' as PersonaId);
    expect(persona?.temperament).toBe('stern');
  });
});

describe('calibrated label honesty', () => {
  /** Parses a calibrated label (`~1250`, `2400+`) back to its numeric value. */
  function parseLabel(label: string): number {
    return Number(label.replace(/[~+]/, ''));
  }

  it('every persona has a defined, non-empty calibratedLabel and botElo (36-slot completeness)', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(persona.calibratedLabel, persona.id).toBeDefined();
      expect(persona.calibratedLabel.trim().length, persona.id).toBeGreaterThan(0);
      expect(persona.botElo, persona.id).toBeDefined();
    }
  });

  it('every calibratedLabel is a rounded estimate, on the top rung a lower limit', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      const isTop = persona.rung === 1800;
      expect(persona.calibratedLabel, persona.id).toMatch(isTop ? /^\d+\+$/ : /^~\d+$/);
      expect(personaRatingIsLowerLimit(persona), persona.id).toBe(isTop);
      expect(personaCalibratedElo(persona), persona.id).toBe(parseLabel(persona.calibratedLabel));
      const value = parseLabel(persona.calibratedLabel);
      expect(value % 50, persona.id).toBe(0);
    }
  });

  it('every calibratedLabel fits the range the API accepts for bot_rating (600 to 2600)', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      expect(parseLabel(persona.calibratedLabel), persona.id).toBeGreaterThanOrEqual(600);
      expect(parseLabel(persona.calibratedLabel), persona.id).toBeLessThanOrEqual(2600);
    }
  });

  it('calibratedLabel is ascending by rung within each style column (monotonicity spot-check)', () => {
    for (const style of ALL_STYLES) {
      const personas = personasForSection(style);
      const values = personas.map((p) => parseLabel(p.calibratedLabel));
      for (let i = 1; i < values.length; i++) {
        const prev = values[i - 1];
        const curr = values[i];
        expect(prev, `${style} rung ${personas[i - 1]?.rung}->${personas[i]?.rung}`).toBeDefined();
        expect(curr, `${style} ${personas[i]?.rung}`).toBeGreaterThan(prev as number);
      }
    }
  });
});

describe('a game against any bot can be stored', () => {
  // `_MIN_BOT_ELO` and `_MAX_BOT_ELO` in `app/schemas/bots.py`: the server answers 422 outside of them, and the
  // finished game is lost. The bottom row comes close to the lower one.
  it('has a setting and a shown rating within the limits of the server', () => {
    for (const persona of Object.values(PERSONA_REGISTRY)) {
      for (const elo of [persona.botElo, personaCalibratedElo(persona)]) {
        expect(elo, persona.id).toBeGreaterThanOrEqual(600);
        expect(elo, persona.id).toBeLessThanOrEqual(2600);
      }
    }
  });
});

describe('the bots from before Phase 289', () => {
  // Engine rating, blend and label as they were with 24 bots. The labels rate them against each other and against
  // humans, so a new row must never move one. A recalibration changes this table on purpose.
  const BEFORE: Record<string, [botElo: number, blend: number, label: string]> = {
    'attacker-800': [700, HUMAN_BLEND, '~1050'],
    'attacker-1000': [1100, HUMAN_BLEND, '~1250'],
    'attacker-1200': [1500, HUMAN_BLEND, '~1500'],
    'attacker-1400': [1900, HUMAN_BLEND, '~1600'],
    'attacker-1600': [1900, LIGHT_BLEND, '~2000'],
    'attacker-1800': [2300, DEEP_BLEND, '2400+'],
    'trickster-800': [700, HUMAN_BLEND, '~1000'],
    'trickster-1000': [1100, HUMAN_BLEND, '~1250'],
    'trickster-1200': [1500, HUMAN_BLEND, '~1350'],
    'trickster-1400': [1900, HUMAN_BLEND, '~1550'],
    'trickster-1600': [1500, DEEP_BLEND, '~2050'],
    'trickster-1800': [2300, DEEP_BLEND, '2400+'],
    'grinder-800': [700, HUMAN_BLEND, '~1100'],
    'grinder-1000': [1100, HUMAN_BLEND, '~1200'],
    'grinder-1200': [1500, HUMAN_BLEND, '~1450'],
    'grinder-1400': [1900, HUMAN_BLEND, '~1700'],
    'grinder-1600': [1500, DEEP_BLEND, '~1950'],
    'grinder-1800': [2300, DEEP_BLEND, '2400+'],
    'wall-800': [700, HUMAN_BLEND, '~1050'],
    'wall-1000': [1100, HUMAN_BLEND, '~1250'],
    'wall-1200': [1500, HUMAN_BLEND, '~1400'],
    'wall-1400': [1900, HUMAN_BLEND, '~1500'],
    'wall-1600': [1900, LIGHT_BLEND, '~1900'],
    'wall-1800': [2300, DEEP_BLEND, '2400+'],
  };

  it('play with the same settings, without a sampling temperature, under the same label', () => {
    for (const [id, [botElo, blend, label]] of Object.entries(BEFORE)) {
      const persona = personaForId(id)!;
      expect(personaBotSettings(persona), id).toEqual({
        botElo,
        blend,
        style: STYLE_SINGLETONS[persona.style],
        samplingTemperature: undefined,
        personaId: id,
      });
      expect(persona.calibratedLabel, id).toBe(label);
    }
  });

  it('leave the sampling temperature to the bottom row, which plays Maia 700 with 1.5', () => {
    const withTemperature = Object.values(PERSONA_REGISTRY).filter((p) => personaBotSettings(p).samplingTemperature !== undefined);
    expect(withTemperature.map((p) => p.id).sort()).toEqual(['attacker-600', 'grinder-600', 'trickster-600', 'wall-600']);
    for (const persona of withTemperature) {
      expect(personaBotSettings(persona), persona.id).toMatchObject({ botElo: 700, blend: HUMAN_BLEND, samplingTemperature: 1.5 });
    }
  });
});

describe('STYLE_SECTION_ORDER', () => {
  it('deep-equals [Attacker, Trickster, Grinder, Wall]', () => {
    expect(STYLE_SECTION_ORDER).toEqual(['Attacker', 'Trickster', 'Grinder', 'Wall']);
  });
});

describe('personasForSection', () => {
  it.each(ALL_STYLES)('returns 9 personas for %s with rung strictly ascending', (style) => {
    const personas = personasForSection(style);
    expect(personas).toHaveLength(9);
    expect(personas.every((p) => p.style === style)).toBe(true);
    const rungs = personas.map((p) => p.rung);
    expect(rungs).toEqual([...rungs].sort((a, b) => a - b));
    expect(new Set(rungs).size).toBe(9);
  });
});

describe('personaForId', () => {
  it('returns the matching persona for a known id', () => {
    const persona = personaForId('attacker-800' as PersonaId);
    expect(persona?.name).toBe('Ziggy the Wasp');
  });

  it('returns undefined for an unrecognized id without throwing', () => {
    expect(() => personaForId('nonexistent-id' as PersonaId)).not.toThrow();
    expect(personaForId('nonexistent-id' as PersonaId)).toBeUndefined();
  });

  it('returns undefined for an undefined id without throwing', () => {
    expect(personaForId(undefined)).toBeUndefined();
  });
});

// Type-level exhaustiveness smoke check: this compiles only if every Persona
// below satisfies the full interface shape — a missing field is a TS error,
// not a runtime one, so this block has no runtime assertions.
function assertPersonaShape(p: Persona): void {
  void p.id;
  void p.style;
  void p.rung;
  void p.botElo;
  void p.calibratedLabel;
  void p.blend;
  void p.name;
  void p.species;
  void p.bio;
  void p.avatarEmoji;
  void p.temperament;
}
for (const persona of Object.values(PERSONA_REGISTRY)) {
  assertPersonaShape(persona);
}
