// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { PublishedRulesBar } from '@/components/train/__tests__/PublishedRulesBar';
import { TrainRulesStepper } from '@/components/train/TrainRulesStepper';
import { isPlayActive } from '@/lib/playActive';
import { TRAIN_SIDE_LAYOUT_QUERY } from '@/lib/trainSideLayout';
import { MODE_RULES } from '@/lib/trainRules';

// The board is a picture; the tests read the position and the arrows it is given.
vi.mock('@/components/board/ChessBoard', () => ({
  ChessBoard: ({ position, arrows }: { position: string; arrows: { width: number }[] }) => (
    <div data-testid="chessboard" data-position={position} data-widths={arrows.map((a) => a.width).join(' ')} />
  ),
}));

const observers = new Set<() => void>();
class ResizeObserverStub {
  private readonly callback: () => void;
  constructor(callback: () => void) {
    this.callback = callback;
    observers.add(callback);
  }
  observe() {}
  unobserve() {}
  disconnect() {
    observers.delete(this.callback);
  }
}

/** A viewport as the Train layout queries see it. */
function stubViewport(width: number, height: number): void {
  const limit = (query: string, name: string): number | null => {
    const found = new RegExp(`\\(${name}:\\s*([\\d.]+)px\\)`).exec(query);
    return found === null ? null : Number(found[1]);
  };
  const matchesOne = (query: string): boolean => {
    const minWidth = limit(query, 'min-width');
    const maxWidth = limit(query, 'max-width');
    const maxHeight = limit(query, 'max-height');
    if (minWidth !== null && width < minWidth) return false;
    if (maxWidth !== null && width > maxWidth) return false;
    if (maxHeight !== null && height > maxHeight) return false;
    if (query.includes('landscape') && width <= height) return false;
    return !(query.includes('portrait') && width > height);
  };
  vi.stubGlobal('matchMedia', (query: string) => ({
    matches: query.split(',').some(matchesOne),
    media: query,
    addEventListener: () => {},
    removeEventListener: () => {},
  }));
}

beforeEach(() => {
  vi.stubGlobal('ResizeObserver', ResizeObserverStub);
});

afterEach(() => {
  cleanup();
  observers.clear();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const RULES = MODE_RULES.threat_check;
const SLUG = RULES.slug;
const STEPS = RULES.steps.length;
const COUNTER = 'blunder-check-window-counter';

function renderStepper(): { onDone: ReturnType<typeof vi.fn>; onBack: ReturnType<typeof vi.fn> } {
  const onDone = vi.fn();
  const onBack = vi.fn();
  render(
    <>
      <TrainRulesStepper rules={RULES} doneLabel="Start" onDone={onDone} onBack={onBack} />
      <PublishedRulesBar />
    </>,
  );
  return { onDone, onBack };
}

describe('TrainRulesStepper', () => {
  it.each([
    ['phone', 375, 647],
    ['desktop', 1280, 800],
  ])('%s: walks through every step and ends on the caller\'s button', (_name, width, height) => {
    stubViewport(width, height);
    const { onDone } = renderStepper();
    for (let step = 1; step < STEPS; step++) {
      expect(screen.getByTestId(COUNTER).textContent).toBe(`${step} of ${STEPS}`);
      expect(screen.getByTestId(`train-rules-text-${SLUG}`).textContent).toBe(RULES.steps[step - 1]?.text);
      expect(screen.getByTestId(`train-rules-caption-${SLUG}`).textContent).toBe(
        RULES.steps[step - 1]?.board.caption,
      );
      expect(screen.getByTestId('chessboard').dataset.position).toBe(RULES.steps[step - 1]?.board.fen);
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
    expect(screen.getByTestId(COUNTER).textContent).toBe(`1 of ${STEPS}`);
    fireEvent.click(screen.getByTestId(`btn-train-rules-back-${SLUG}`));
    expect(onBack).toHaveBeenCalledTimes(1);
  });

  // The solutions' rule: the bottom bar below lg, except on a phone held sideways.
  it.each([
    [375, 553, 'bar'],
    [704, 845, 'bar'],
    [816, 528, 'bar'],
    [933, 617, 'bar'],
    [852, 393, 'row'],
    [1280, 800, 'row'],
  ])('at %ix%i Back and Next are in the %s', (width, height, place) => {
    stubViewport(width, height);
    renderStepper();
    expect(screen.queryByTestId('train-rules-action-bar') !== null).toBe(place === 'bar');
    expect(screen.queryByTestId('train-rules-action-row') !== null).toBe(place === 'row');
  });

  it('uses the drill\'s stage: the bubble in the side column beside the board', () => {
    stubViewport(1280, 800);
    renderStepper();
    const side = screen.getByTestId('blunder-check-side-panel');
    expect(side.contains(screen.getByTestId(`train-rules-text-${SLUG}`))).toBe(true);
    expect(side.contains(screen.getByTestId(`btn-train-rules-next-${SLUG}`))).toBe(true);
    expect(side.contains(screen.getByTestId('chessboard'))).toBe(false);
    // No session: no points and no settings button in the progress row.
    expect(screen.queryByTestId('train-session-score')).toBeNull();
    expect(screen.queryByTestId('btn-blunder-check-settings')).toBeNull();
    expect(matchMedia(TRAIN_SIDE_LAYOUT_QUERY).matches).toBe(true);
  });

  it('stacked: the board shrinks until the text under it fits on the screen', () => {
    stubViewport(375, 647);
    const SCREEN_PX = 647;
    const STAGE_PX = 635;
    const BOARD_PX = 315;
    vi.spyOn(document.documentElement, 'clientHeight', 'get').mockReturnValue(SCREEN_PX);
    vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockImplementation(function (this: HTMLElement) {
      return this.dataset.testid === `train-rules-stage-${SLUG}` ? STAGE_PX : BOARD_PX;
    });
    renderStepper();
    act(() => observers.forEach((measure) => measure()));
    // 647 less the 320px around the board and the 72px of the bottom bar, plus the 28px bar slot.
    const row = screen.getByTestId('blunder-check-eval-bar-placeholder').parentElement?.parentElement;
    expect(row?.style.maxWidth).toBe('283px');
  });

  it('every step is laid out at once, so nothing moves between steps, and only one is readable', () => {
    renderStepper();
    const text = screen.getByTestId(`train-rules-text-${SLUG}`);
    const cell = text.closest('.col-start-1');
    expect(cell?.parentElement?.children).toHaveLength(STEPS);
    const hidden = [...(cell?.parentElement?.children ?? [])].filter((e) => e.getAttribute('aria-hidden') === 'true');
    expect(hidden).toHaveLength(STEPS - 1);
    expect(hidden.every((e) => e.classList.contains('invisible'))).toBe(true);
  });

  it('draws the smaller threat thinner than the biggest one, as the solution does', () => {
    renderStepper();
    // The step with two threats, after the purpose and the single threat.
    fireEvent.click(screen.getByTestId(`btn-train-rules-next-${SLUG}`));
    fireEvent.click(screen.getByTestId(`btn-train-rules-next-${SLUG}`));
    const [smaller, biggest] = (screen.getByTestId('chessboard').dataset.widths ?? '').split(' ').map(Number);
    expect(smaller).toBeLessThan(biggest ?? 0);
  });

  it('takes the drills\' frame while it is on screen', () => {
    renderStepper();
    expect(isPlayActive()).toBe(true);
    cleanup();
    expect(isPlayActive()).toBe(false);
    expect(screen.queryByTestId('train-rules-action-bar')).toBeNull();
  });

  // trainRules pairs Blunder Check's texts and boards by index.
  it.each(Object.values(MODE_RULES).map((rules) => [rules.slug, rules] as const))(
    'every %s step has an example board',
    (_slug, rules) => {
      expect(rules.steps.every((step) => step.board?.fen.length > 0)).toBe(true);
    },
  );
});
