/**
 * The Threat Check rules copy (Phase 283 AC-12): a sequence is played through, so no line may
 * still say that a wrong answer ends it, and one line states the new rule.
 */
import { describe, expect, it } from 'vitest';
import { MODE_RULES, THREAT_CHECK_RULES } from '@/lib/trainRules';

const STEP_TEXTS = MODE_RULES.threat_check.steps.map((step) => step.text);
const ENDS_THE_SEQUENCE = /ends? (the|a|its) sequence|sequence ends/i;

describe('the Threat Check rules', () => {
  it('never say that a wrong answer ends the sequence', () => {
    for (const text of [...THREAT_CHECK_RULES, ...STEP_TEXTS]) {
      expect(text, text).not.toMatch(ENDS_THE_SEQUENCE);
    }
  });

  it('say that a wrong answer scores nothing and the sequence goes on, on the card and in the steps', () => {
    const goesOn = /scores nothing,? and the sequence goes on/;
    expect(THREAT_CHECK_RULES.some((line) => goesOn.test(line))).toBe(true);
    expect(STEP_TEXTS.some((text) => goesOn.test(text))).toBe(true);
  });

  it('place the better move after the last question, without a condition', () => {
    expect(STEP_TEXTS.join(' ')).not.toContain('If you reach');
  });
});
