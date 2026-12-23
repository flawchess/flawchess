// @vitest-environment jsdom
import { describe, it, expect, afterEach } from 'vitest';
import { render, cleanup } from '@testing-library/react';
import { SquareMarkerGroup, type SquareMarker } from '../boardMarkers';
import { MAIA_ACCENT, GREAT_ACCENT, BOOK_MARKER_COLOR, GAME_END_MARKER_COLOR, SEV_FACEPALM } from '@/lib/theme';

const SQ_SIZE = 64;

function renderMarker(marker: SquareMarker) {
  return render(
    <svg data-testid="board-svg">
      <SquareMarkerGroup marker={marker} sqSize={SQ_SIZE} flipped={false} />
    </svg>,
  );
}

describe('SquareMarkerGroup', () => {
  afterEach(() => {
    cleanup();
  });

  it('renders the violet gem badge with no severity text for a gem marker', () => {
    const { container } = renderMarker({ square: 'e4', gem: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    expect(circle?.getAttribute('fill')).toBe(MAIA_ACCENT);

    // Nested lucide Gem icon renders as an inner <svg>.
    const nestedIcon = container.querySelectorAll('svg');
    expect(nestedIcon.length).toBeGreaterThan(1);

    // No severity NAG glyph text emitted.
    const text = container.querySelector('text');
    expect(text).toBeNull();
    expect(container.textContent).not.toContain('??');
    expect(container.textContent).not.toContain('?!');
  });

  it('still renders the "??" severity glyph for a blunder marker (regression)', () => {
    const { container } = renderMarker({ square: 'e4', severity: 'blunder' });

    const text = container.querySelector('text');
    expect(text?.textContent).toBe('??');

    // No gem icon rendered.
    const nestedIcon = container.querySelectorAll('svg');
    expect(nestedIcon.length).toBe(1);
  });

  it('renders the dark red "???" facepalm badge for a facepalm blunder marker', () => {
    const { container } = renderMarker({ square: 'e4', severity: 'blunder', facepalm: true });
    // Three overlapping "?" texts, each outlined in the dot color.
    const texts = Array.from(container.querySelectorAll('text'));
    expect(texts.map((t) => t.textContent)).toEqual(['?', '?', '?']);
    expect(texts[0]?.getAttribute('stroke')).toBe(SEV_FACEPALM);
    expect(container.querySelector('circle')?.getAttribute('fill')).toBe(SEV_FACEPALM);
  });

  it('ignores the facepalm flag on a non-blunder marker', () => {
    const { container } = renderMarker({ square: 'e4', severity: 'mistake', facepalm: true });
    expect(container.querySelector('text')?.textContent).toBe('?');
  });

  // Book marker on the board corner marker.
  it('renders the muted book badge with a BookOpen glyph for a book marker', () => {
    const { container } = renderMarker({ square: 'e4', book: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    expect(circle?.getAttribute('fill')).toBe(BOOK_MARKER_COLOR);

    // Nested lucide BookOpen icon renders as an inner <svg>.
    const nestedIcon = container.querySelectorAll('svg');
    expect(nestedIcon.length).toBeGreaterThan(1);

    // No severity NAG glyph text emitted.
    const text = container.querySelector('text');
    expect(text).toBeNull();
  });

  it('still renders the gem badge when both gem and book could apply (ordering regression)', () => {
    const { container } = renderMarker({ square: 'e4', gem: true, book: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    // Gem takes precedence over book — same as the shipped fill.
    expect(circle?.getAttribute('fill')).toBe(MAIA_ACCENT);
    expect(circle?.getAttribute('fill')).not.toBe(BOOK_MARKER_COLOR);
  });

  // Great marker on the board corner marker.
  it('renders the blue great badge with a "!" glyph (GreatMoveIcon-equivalent) for a great marker', () => {
    const { container } = renderMarker({ square: 'e4', great: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    expect(circle?.getAttribute('fill')).toBe(GREAT_ACCENT);

    // Nested SVG glyph (the hand-drawn "!" — line + dot) renders as an inner <svg>.
    const nestedSvg = container.querySelectorAll('svg');
    expect(nestedSvg.length).toBeGreaterThan(1);
    expect(container.querySelector('line')).not.toBeNull();

    // No severity NAG glyph text emitted.
    const text = container.querySelector('text');
    expect(text).toBeNull();
  });

  it('still renders the gem badge when both gem and great could apply (mutually exclusive by construction, same precedence tier)', () => {
    const { container } = renderMarker({ square: 'e4', gem: true, great: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    // Gem is checked first — same precedence tier as great, gem wins by ordering.
    expect(circle?.getAttribute('fill')).toBe(MAIA_ACCENT);
    expect(circle?.getAttribute('fill')).not.toBe(GREAT_ACCENT);
  });

  it('great badge renders instead of the book badge when both could apply', () => {
    const { container } = renderMarker({ square: 'e4', great: true, book: true });

    const circle = container.querySelector('circle');
    expect(circle).not.toBeNull();
    expect(circle?.getAttribute('fill')).toBe(GREAT_ACCENT);
    expect(circle?.getAttribute('fill')).not.toBe(BOOK_MARKER_COLOR);
  });

  // The Train reveal dims badges outside the focused move.
  it('puts the marker opacity on its root <g> (dim, never hide)', () => {
    const { container } = renderMarker({ square: 'e4', best: true, opacity: 0.32 });
    const root = container.querySelector('svg > g');
    expect(root?.getAttribute('opacity')).toBe('0.32');
  });

  it('renders no opacity attribute when the marker has none, so every other caller is unchanged', () => {
    const { container } = renderMarker({ square: 'e4', best: true });
    const root = container.querySelector('svg > g');
    expect(root).not.toBeNull();
    expect(root?.hasAttribute('opacity')).toBe(false);
  });

  // End-of-game badge (lib/gameEnd).
  it.each(['checkmate', 'resignation', 'timeout', 'abandoned', 'draw'] as const)(
    'renders one neutral badge for a game that ended by %s',
    (gameEnd) => {
      const { container, getByTestId } = renderMarker({ square: 'e4', gameEnd });
      expect(getByTestId(`game-end-badge-${gameEnd}`)).toBeDefined();
      expect(container.querySelector('circle')?.getAttribute('fill')).toBe(GAME_END_MARKER_COLOR);
    },
  );

  it('draws the end-of-game badge beside the move badge, not over it', () => {
    const { container } = renderMarker({ square: 'e4', best: true, gameEnd: 'draw' });
    const [move, end] = [...container.querySelectorAll('circle')].map((c) => ({
      cx: Number(c.getAttribute('cx')),
      r: Number(c.getAttribute('r')),
    }));
    expect(move!.cx - end!.cx).toBeGreaterThanOrEqual(move!.r + end!.r - 0.001);
  });

  it('keeps the end-of-game badge of a corner king inside the board', () => {
    const { container } = renderMarker({ square: 'h8', gameEnd: 'checkmate' });
    const circle = container.querySelector('circle')!;
    const [cx, cy, r] = ['cx', 'cy', 'r'].map((a) => Number(circle.getAttribute(a)));
    expect(cy! - r!).toBeGreaterThanOrEqual(0);
    expect(cx! + r!).toBeLessThanOrEqual(SQ_SIZE * 8);
  });
});
