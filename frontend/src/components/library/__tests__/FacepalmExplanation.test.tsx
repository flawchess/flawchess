// @vitest-environment jsdom
/**
 * FacepalmExplanation: the one shared explanation copy (D-23). Pins the floored
 * heading percent and the "your" / "their" switch.
 */
import { describe, it, expect, afterEach } from 'vitest';
import { cleanup, render } from '@testing-library/react';
import { typeLinePartText } from '@/lib/facepalm';
import { FacepalmExplanation } from '../FacepalmExplanation';

afterEach(cleanup);

describe('FacepalmExplanation', () => {
  it('heads with the floored percent and speaks of your level by default', () => {
    const { container } = render(<FacepalmExplanation score={0.957} typeLine="allowed_material" />);
    expect(container.textContent).toContain('Facepalm score 95%');
    expect(container.textContent).toContain('a player at your level');
    expect(container.textContent).not.toContain('their level');
  });

  it('speaks of their level for an opponent blunder', () => {
    const { container } = render(<FacepalmExplanation score={0.4} typeLine={null} audience="opponent" />);
    expect(container.textContent).toContain('Facepalm score 40%');
    expect(container.textContent).toContain('a player at their level');
    expect(container.textContent).not.toContain('your level');
  });

  it.each([
    ['allowed_material', 'Loses material.'],
    ['allowed_mate', 'Allows checkmate.'],
    ['missed_material', 'Missed a material win.'],
    ['missed_mate', 'Missed checkmate.'],
  ] as const)('names %s in the strip\'s words (266 D-15)', (typeLine, sentence) => {
    const { getByTestId } = render(<FacepalmExplanation score={0.8} typeLine={typeLine} />);
    expect(getByTestId('facepalm-explanation-type').textContent).toBe(sentence);
  });

  it('says the same as the strip and the avatar for every type line', () => {
    for (const typeLine of ['allowed_material', 'allowed_mate', 'missed_material', 'missed_mate'] as const) {
      const { getByTestId, unmount } = render(<FacepalmExplanation score={0.8} typeLine={typeLine} />);
      const text = getByTestId('facepalm-explanation-type').textContent ?? '';
      expect(text.toLowerCase()).toBe(`${typeLinePartText(typeLine)}.`);
      unmount();
    }
  });

  it('keeps the type line for an opponent blunder', () => {
    const { getByTestId } = render(<FacepalmExplanation score={0.8} typeLine="missed_mate" audience="opponent" />);
    expect(getByTestId('facepalm-explanation-type').textContent).toBe('Missed checkmate.');
  });

  it('names no type when the blunder has no type line', () => {
    const { queryByTestId, container } = render(<FacepalmExplanation score={0.8} typeLine={null} />);
    expect(queryByTestId('facepalm-explanation-type')).toBeNull();
    expect(container.textContent).toContain('Facepalm score 80%');
  });
});
