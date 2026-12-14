// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { TrainRulesStepper } from '@/components/train/TrainRulesStepper';
import { MODE_RULES } from '@/lib/trainRules';

// The board is a picture; the test reads only the width it is given.
vi.mock('@/components/board/MiniBoard', () => ({
  MiniBoard: ({ size }: { size?: number }) => <div data-testid="mini-board" data-size={size} />,
}));

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** A viewport of the given height, as `matchMedia` answers `(max-height: Npx)` queries. With
 * `side`, the Train side-layout query (`min-width: 1024px`, ...) matches too. */
function stubViewportHeight(heightPx: number, side = false): void {
  vi.stubGlobal('matchMedia', (query: string) => {
    const max = /max-height:\s*([\d.]+)px/.exec(query);
    const isSideQuery = query.includes('min-width: 1024px');
    return {
      matches: (max !== null && heightPx <= Number(max[1])) || (side && isSideQuery),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    };
  });
}

const RULES = MODE_RULES.threat_check;
const SLUG = RULES.slug;
const STEPS = RULES.steps.length;

function renderStepper(): { onDone: ReturnType<typeof vi.fn>; onBack: ReturnType<typeof vi.fn> } {
  const onDone = vi.fn();
  const onBack = vi.fn();
  render(<TrainRulesStepper rules={RULES} doneLabel="Start" onDone={onDone} onBack={onBack} />);
  return { onDone, onBack };
}

describe('TrainRulesStepper', () => {
  it('walks through every step and ends on the caller\'s button', () => {
    const { onDone } = renderStepper();
    for (let step = 1; step < STEPS; step++) {
      expect(screen.getByTestId(`train-rules-count-${SLUG}`).textContent).toBe(`${step} of ${STEPS}`);
      fireEvent.click(screen.getByTestId(`btn-train-rules-next-${SLUG}`));
    }
    const done = screen.getByTestId(`btn-train-rules-done-${SLUG}`);
    expect(done.textContent).toBe('Start');
    expect(onDone).not.toHaveBeenCalled();
    fireEvent.click(done);
    expect(onDone).toHaveBeenCalledTimes(1);
  });

  it('Back leaves from the first step and steps back from a later one', () => {
    const { onBack } = renderStepper();
    fireEvent.click(screen.getByTestId(`btn-train-rules-next-${SLUG}`));
    fireEvent.click(screen.getByTestId(`btn-train-rules-back-${SLUG}`));
    expect(onBack).not.toHaveBeenCalled();
    expect(screen.getByTestId(`train-rules-count-${SLUG}`).textContent).toBe(`1 of ${STEPS}`);
    fireEvent.click(screen.getByTestId(`btn-train-rules-back-${SLUG}`));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  // Bug fix (Phase 282 UAT): at 375x553 the Next button was below the bottom bar on every step
  // with a board, and the card's dialog was taller than the screen at 375x647 and 933x617. The
  // board shrinks in two steps with the viewport height; 800 and up keeps the full one.
  it.each([
    [528, '128'],
    [553, '128'],
    [617, '200'],
    [647, '200'],
    [663, '200'],
    [800, '240'],
    [845, '240'],
  ])('at a viewport %i px high the example board is %s px wide', (height, size) => {
    stubViewportHeight(height);
    renderStepper();
    expect(screen.getByTestId('mini-board').dataset.size).toBe(size);
  });

  // Side layout (owner, 2026-12-14): the board sits beside the text, so it is sized by the
  // height alone, larger than the stacked one.
  it.each([
    [393, '200'],
    [528, '240'],
    [617, '320'],
    [700, '320'],
    [1080, '400'],
  ])('in the side layout at a viewport %i px high the example board is %s px wide', (height, size) => {
    stubViewportHeight(height, true);
    renderStepper();
    expect(screen.getByTestId('mini-board').dataset.size).toBe(size);
  });

  it('puts the board on the left and the bubble with the buttons on the right in the side layout', () => {
    stubViewportHeight(1080, true);
    renderStepper();
    const row = screen.getByTestId(`train-rules-${SLUG}`);
    const side = screen.getByTestId(`train-rules-side-${SLUG}`);
    expect(row.firstElementChild).toBe(screen.getByTestId(`train-rules-board-${SLUG}`));
    expect(row.lastElementChild).toBe(side);
    expect(side.contains(screen.getByTestId(`train-rules-text-${SLUG}`))).toBe(true);
    expect(side.contains(screen.getByTestId(`btn-train-rules-next-${SLUG}`))).toBe(true);
  });

  it('stacks the bubble above the board below the side layout', () => {
    stubViewportHeight(800);
    renderStepper();
    expect(screen.queryByTestId(`train-rules-side-${SLUG}`)).toBeNull();
    const text = screen.getByTestId(`train-rules-text-${SLUG}`);
    const board = screen.getByTestId(`train-rules-board-${SLUG}`);
    expect(text.compareDocumentPosition(board) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  // Every step of both modes shows a board, so the two columns hold on every step.
  it.each(Object.values(MODE_RULES).map((rules) => [rules.slug, rules] as const))(
    'every %s step has an example board',
    (_slug, rules) => {
      expect(rules.steps.every((step) => step.board !== undefined)).toBe(true);
    },
  );

  // Bug fix (Phase 282 UAT): two full-width buttons in one row made the row twice the screen
  // wide on a phone, with Next off-screen. jsdom has no layout, so the contract is the classes:
  // the two share the row (flex-1) and neither claims the full width.
  it('Back and Next share one row on a phone instead of each taking the full width', () => {
    renderStepper();
    const back = screen.getByTestId(`btn-train-rules-back-${SLUG}`);
    const next = screen.getByTestId(`btn-train-rules-next-${SLUG}`);
    expect(back.parentElement).toBe(next.parentElement);
    // The step count shares that row: a line of its own made the dialog too tall for a phone.
    expect(screen.getByTestId(`train-rules-count-${SLUG}`).parentElement).toBe(back.parentElement);
    for (const button of [back, next]) {
      const classes = button.className.split(/\s+/);
      expect(classes).not.toContain('w-full');
      expect(classes).toContain('flex-1');
    }
  });
});
