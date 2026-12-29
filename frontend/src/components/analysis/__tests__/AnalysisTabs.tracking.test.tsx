// @vitest-environment jsdom
/**
 * Analysis-board tracking: tab switches, PGN/FEN
 * menu (paste open, Copy PGN, Copy FEN), the Maia ELO slider (commit-only + reset) and the play-style
 * temperature slider (3-value bucket, commit-only).
 *
 * Sliders are driven through the real Radix primitive via keyboard (Radix fires
 * onValueChange AND onValueCommit for one arrow press) and, to prove the
 * commit-only contract, via pointer events where onValueChange fires on
 * pointer-down and onValueCommit only on pointer-up.
 */

import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { useState } from 'react';
import { act, cleanup, fireEvent, render as rtlRender, screen, type RenderOptions } from '@testing-library/react';

import { TabsContent } from '@/components/ui/tabs';
import { AnalysisTabs, PgnFenMenuItems, type PgnFenMenuItemsProps } from '../AnalysisTabs';
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';

/** The PGN/FEN items in a bare menu: in the app they sit in AnalysisMoreMenu, whose router
 *  and settings dependencies these tracking tests don't need. */
function PgnFenMenuHarness(props: PgnFenMenuItemsProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger data-testid="pgn-fen-harness-trigger">PGN/FEN</DropdownMenuTrigger>
      <DropdownMenuContent>
        <PgnFenMenuItems {...props} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
import { EloSelector } from '../EloSelector';
import { TemperatureSelector, TEMPERATURE_DEFAULT, sliderPositionToTemperature } from '../TemperatureSelector';
import { MAIA_ELO_LADDER } from '@/lib/maiaEncoding';
import { SLIDER_TRACK_DEBOUNCE_MS } from '@/hooks/useDebouncedTrackFeature';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

const SLIDER_WIDTH_PX = 1000;

beforeAll(() => {
  Object.defineProperty(window, 'matchMedia', {
    writable: true,
    value: vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  });
  class ResizeObserverStub {
    observe() {}
    unobserve() {}
    disconnect() {}
  }
  (globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver = ResizeObserverStub;
  // Radix Slider pointer drag needs pointer capture and a measurable track.
  Element.prototype.setPointerCapture = vi.fn();
  Element.prototype.releasePointerCapture = vi.fn();
  Element.prototype.hasPointerCapture = vi.fn(() => true);
});

let track: ReturnType<typeof vi.fn>;

beforeEach(() => {
  track = vi.fn();
  window.umami = { track, identify: vi.fn() };
  window.history.pushState({}, '', '/analysis');
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  delete window.umami;
  window.history.pushState({}, '', '/');
});

/** Drag the slider root from pointer-down to pointer-up at a horizontal position. */
function dragSliderTo(root: HTMLElement, fraction: number): { change: () => void; commit: () => void } {
  root.getBoundingClientRect = () =>
    ({ left: 0, right: SLIDER_WIDTH_PX, width: SLIDER_WIDTH_PX, top: 0, bottom: 10, height: 10, x: 0, y: 0 }) as DOMRect;
  const clientX = fraction * SLIDER_WIDTH_PX;
  return {
    change: () => {
      fireEvent.pointerDown(root, { clientX, button: 0, pointerId: 1 });
    },
    commit: () => {
      fireEvent.pointerUp(root, { clientX, button: 0, pointerId: 1 });
    },
  };
}

// Radix only fires onValueCommit when the value actually changed since the drag
// started, so drag tests need a stateful parent (a fixed `value` never moves).
function StatefulElo({ onChange }: { onChange: (elo: number) => void }) {
  const [elo, setElo] = useState(1500);
  return (
    <EloSelector
      value={elo}
      onChange={(next) => {
        setElo(next);
        onChange(next);
      }}
    />
  );
}

function StatefulTemperature() {
  const [temperature, setTemperature] = useState(TEMPERATURE_DEFAULT);
  return <TemperatureSelector value={temperature} onChange={setTemperature} />;
}

function renderTabs() {
  return render(
    <AnalysisTabs
      evalChartReady={false}
      evalPending={false}
      hasGameStats={false}
      movesTab={<div data-testid="moves-content" />}
      evalTab={<div data-testid="eval-content" />}
      humanTab={<div data-testid="human-content" />}
      flawChessTab={<div data-testid="flawchess-content" />}
      statsTab={null}
    />,
  );
}

describe('AnalysisTabs tab-switch tracking', () => {
  it('sends nothing on render', () => {
    renderTabs();
    expect(track).not.toHaveBeenCalled();
  });

  it.each(['eval', 'human', 'flawchess'] as const)('sends one tab-switch for the %s tab', (tab) => {
    renderTabs();
    fireEvent.mouseDown(screen.getByTestId(`analysis-tab-${tab}`), { button: 0, ctrlKey: false });
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('tab-switch', { page: 'analysis', target: tab });
  });
});

// Phase 267: the two-column layout drops the Eval tab and pins the Stockfish strip above the
// tab bar. Its tabs keep their targets (AC-12), and the strip never fires a tab-switch.
function renderTwoColumnTabs() {
  return render(
    <AnalysisTabs
      evalChartReady
      evalPending={false}
      hasGameStats={false}
      pinnedStrip={<div data-testid="strip-content" />}
      movesTab={<TabsContent value="moves" data-testid="moves-content" />}
      evalTab={null}
      humanTab={<TabsContent value="human" data-testid="human-content" />}
      flawChessTab={<TabsContent value="flawchess" data-testid="flawchess-content" />}
      statsTab={<TabsContent value="stats" data-testid="stats-content" />}
    />,
  );
}

describe('AnalysisTabs two-column tab set (Phase 267)', () => {
  it('has no Eval tab and keeps the strip above the tab bar', () => {
    renderTwoColumnTabs();
    expect(screen.queryByTestId('analysis-tab-eval')).toBeNull();
    const strip = screen.getByTestId('analysis-stockfish-strip');
    expect(strip.compareDocumentPosition(screen.getByRole('tablist')) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it.each(['human', 'flawchess', 'stats', 'moves'] as const)('sends one tab-switch for the %s tab', (tab) => {
    renderTwoColumnTabs();
    // Moves is the default tab, so open another one first.
    if (tab === 'moves') {
      fireEvent.mouseDown(screen.getByTestId('analysis-tab-human'), { button: 0, ctrlKey: false });
      track.mockClear();
    }
    fireEvent.mouseDown(screen.getByTestId(`analysis-tab-${tab}`), { button: 0, ctrlKey: false });
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('tab-switch', { page: 'analysis', target: tab });
  });

  it('keeps the same strip node across tab switches (no remount)', () => {
    renderTwoColumnTabs();
    const strip = screen.getByTestId('strip-content');
    for (const tab of ['human', 'flawchess', 'stats', 'moves'] as const) {
      fireEvent.mouseDown(screen.getByTestId(`analysis-tab-${tab}`), { button: 0, ctrlKey: false });
      expect(screen.getByTestId('strip-content')).toBe(strip);
    }
  });
});

describe('PgnFenMenuItems', () => {
  const SHOWN_FEN = 'rnbqkbnr/pppp1ppp/8/4p3/4P3/8/PPPP1PPP/RNBQKBNR w KQkq e6 0 2';
  const TREE_PGN = '[Result "*"]\n\n1. e4 e5 *\n';
  const SHARE_PATH = '/analysis?game_id=3257944&ply=24';
  let getPgn: ReturnType<typeof vi.fn<() => string>>;
  let getShareUrl: ReturnType<typeof vi.fn<() => string>>;
  beforeEach(() => {
    getPgn = vi.fn(() => TREE_PGN);
    getShareUrl = vi.fn(() => SHARE_PATH);
  });

  /** Radix DropdownMenu opens on pointerdown or Enter, never on a bare click. */
  function openMenu(): void {
    fireEvent.keyDown(screen.getByTestId('pgn-fen-harness-trigger'), { key: 'Enter' });
  }

  it('opening the menu alone sends nothing and does not open the paste modal', () => {
    const onOpenPasteModal = vi.fn();
    render(<PgnFenMenuHarness onOpenPasteModal={onOpenPasteModal} fen={SHOWN_FEN} getPgn={getPgn} getShareUrl={getShareUrl} />);
    openMenu();
    expect(screen.getByTestId('analysis-menu-import')).toBeTruthy();
    expect(onOpenPasteModal).not.toHaveBeenCalled();
    expect(getPgn).not.toHaveBeenCalled();
    expect(track).not.toHaveBeenCalled();
  });

  it('Import opens the paste modal and sends one board-tool paste-open', () => {
    const onOpenPasteModal = vi.fn();
    render(<PgnFenMenuHarness onOpenPasteModal={onOpenPasteModal} fen={SHOWN_FEN} getPgn={getPgn} getShareUrl={getShareUrl} />);
    openMenu();
    fireEvent.click(screen.getByTestId('analysis-menu-import'));
    expect(onOpenPasteModal).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'paste-open' });
  });

  it('Copy FEN writes the full FEN of the shown position and sends one board-tool fen-copy', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    const onOpenPasteModal = vi.fn();
    render(<PgnFenMenuHarness onOpenPasteModal={onOpenPasteModal} fen={SHOWN_FEN} getPgn={getPgn} getShareUrl={getShareUrl} />);
    openMenu();
    await act(async () => {
      fireEvent.click(screen.getByTestId('analysis-menu-copy-fen'));
    });
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(SHOWN_FEN);
    expect(onOpenPasteModal).not.toHaveBeenCalled();
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'fen-copy' });
  });

  it('Copy PGN writes the built PGN and sends one board-tool pgn-copy', async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    render(<PgnFenMenuHarness onOpenPasteModal={vi.fn()} fen={SHOWN_FEN} getPgn={getPgn} getShareUrl={getShareUrl} />);
    openMenu();
    await act(async () => {
      fireEvent.click(screen.getByTestId('analysis-menu-copy-pgn'));
    });
    expect(getPgn).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledTimes(1);
    expect(writeText).toHaveBeenCalledWith(TREE_PGN);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'pgn-copy' });
  });

  it('Copy FEN survives a rejected clipboard write', async () => {
    const writeText = vi.fn().mockRejectedValue(new Error('denied'));
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
    render(<PgnFenMenuHarness onOpenPasteModal={vi.fn()} fen={SHOWN_FEN} getPgn={getPgn} getShareUrl={getShareUrl} />);
    openMenu();
    await act(async () => {
      fireEvent.click(screen.getByTestId('analysis-menu-copy-fen'));
    });
    expect(writeText).toHaveBeenCalledWith(SHOWN_FEN);
  });
});

describe('PgnFenMenuItems share/copy link', () => {
  const SHARE_PATH = '/analysis?game_id=3257944&ply=24';
  const SHARE_URL = `${window.location.origin}${SHARE_PATH}`;
  const originalMatchMedia = window.matchMedia;
  let writeText: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'clipboard', { value: { writeText }, configurable: true });
  });
  afterEach(() => {
    Object.defineProperty(navigator, 'share', { value: undefined, configurable: true });
    window.matchMedia = originalMatchMedia;
  });

  /** A touch device with the Web Share API (phone). */
  function mockPhone(share: ReturnType<typeof vi.fn>): void {
    Object.defineProperty(navigator, 'share', { value: share, configurable: true });
    window.matchMedia = vi.fn((query: string) => ({ matches: query === '(pointer: coarse)' }) as MediaQueryList);
  }

  function renderAndClick(): Promise<void> {
    render(<PgnFenMenuHarness onOpenPasteModal={vi.fn()} fen="fen" getPgn={() => 'pgn'} getShareUrl={() => SHARE_PATH} />);
    fireEvent.keyDown(screen.getByTestId('pgn-fen-harness-trigger'), { key: 'Enter' });
    return act(async () => {
      fireEvent.click(screen.getByTestId('analysis-menu-share-link'));
    });
  }

  it('desktop: copies the absolute link and sends one board-tool link-copy', async () => {
    await renderAndClick();
    expect(writeText).toHaveBeenCalledWith(SHARE_URL);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'link-copy' });
  });

  it('desktop with navigator.share still copies (share sheet is for touch devices)', async () => {
    const share = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, 'share', { value: share, configurable: true });
    await renderAndClick();
    expect(share).not.toHaveBeenCalled();
    expect(writeText).toHaveBeenCalledWith(SHARE_URL);
  });

  it('phone: opens the share sheet with the absolute link and sends one board-tool link-share', async () => {
    const share = vi.fn().mockResolvedValue(undefined);
    mockPhone(share);
    await renderAndClick();
    expect(share).toHaveBeenCalledWith({ url: SHARE_URL });
    expect(writeText).not.toHaveBeenCalled();
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'link-share' });
  });

  it('phone: a dismissed share sheet does nothing more', async () => {
    mockPhone(vi.fn().mockRejectedValue(new DOMException('cancelled', 'AbortError')));
    await renderAndClick();
    expect(writeText).not.toHaveBeenCalled();
  });

  it('phone: a failed share falls back to copying, without a second event', async () => {
    mockPhone(vi.fn().mockRejectedValue(new DOMException('no activation', 'NotAllowedError')));
    await renderAndClick();
    expect(writeText).toHaveBeenCalledWith(SHARE_URL);
    expect(track).toHaveBeenCalledTimes(1);
  });
});

describe('EloSelector tracking', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('fires option-change elo once per drag, on commit, with the snapped ladder rung', () => {
    const onChange = vi.fn();
    render(<StatefulElo onChange={onChange} />);
    const drag = dragSliderTo(screen.getByRole('slider').closest('[data-slot="slider"]') as HTMLElement, 0.5);

    drag.change();
    // The slider moved (onChange fired) but the drag is not finished: nothing tracked.
    expect(onChange).toHaveBeenCalled();
    expect(track).not.toHaveBeenCalled();

    drag.commit();
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    const [name, props] = track.mock.calls[0] as [string, { page: string; target: string; value: string }];
    expect(name).toBe('option-change');
    expect(props.page).toBe('analysis');
    expect(props.target).toBe('elo');
    // Never a free number: the value is one of the Maia ladder rungs.
    expect(MAIA_ELO_LADDER.map(String)).toContain(props.value);
  });

  it('fires once for a keyboard step (one commit)', () => {
    render(<EloSelector value={1500} onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'elo', value: '1600' });
  });

  it('collapses a burst of keyboard steps into one event, with onChange still synchronous', () => {
    const onChange = vi.fn();
    render(<StatefulElo onChange={onChange} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    // The engine path is never delayed: onChange fired for every step before any timer ran.
    expect(onChange).toHaveBeenCalledTimes(3);
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'elo', value: '1800' });
  });

  it('sends one event per step when steps are separated by more than the window', () => {
    render(<StatefulElo onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(2);
    expect(track).toHaveBeenNthCalledWith(1, 'option-change', { page: 'analysis', target: 'elo', value: '1600' });
    expect(track).toHaveBeenNthCalledWith(2, 'option-change', { page: 'analysis', target: 'elo', value: '1700' });
  });

  it('flushes a pending event on unmount', () => {
    const { unmount } = render(<StatefulElo onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    expect(track).not.toHaveBeenCalled();
    unmount();
    expect(track).toHaveBeenCalledTimes(1);
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
  });

  it('reset button fires board-tool elo-reset and calls onReset', () => {
    const onReset = vi.fn();
    render(<EloSelector value={1700} onChange={vi.fn()} defaultElo={1500} onReset={onReset} />);
    fireEvent.click(screen.getByTestId('analysis-elo-selector-reset'));
    expect(onReset).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('board-tool', { page: 'analysis', target: 'elo-reset' });
  });

  it('is attributed to the bots page on the Bots setup screen route', () => {
    window.history.pushState({}, '', '/bots');
    render(<EloSelector value={1500} onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowLeft' });
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledWith('option-change', { page: 'bots', target: 'elo', value: '1400' });
  });
});

describe('TemperatureSelector tracking', () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it('fires once per drag on commit, never on change alone, with a bucket not a float', () => {
    render(<StatefulTemperature />);
    const drag = dragSliderTo(screen.getByRole('slider').closest('[data-slot="slider"]') as HTMLElement, 0.9);

    drag.change();
    expect(track).not.toHaveBeenCalled();

    drag.commit();
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'temperature', value: 'higher' });
  });

  it('commits below the default as lower', () => {
    render(<TemperatureSelector value={TEMPERATURE_DEFAULT} onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowLeft' });
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'temperature', value: 'lower' });
  });

  it('collapses a held arrow key (five steps) into one lower event', () => {
    render(<StatefulTemperature />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    for (let i = 0; i < 5; i += 1) fireEvent.keyDown(thumb, { key: 'ArrowLeft' });
    expect(track).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'temperature', value: 'lower' });
  });

  it('commits exactly at the default as default', () => {
    // One step right of center, then one step left lands back on position 0.
    render(<TemperatureSelector value={sliderPositionToTemperature(0.01)} onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowLeft' });
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', { page: 'analysis', target: 'temperature', value: 'default' });
  });

  it('never sends the raw temperature float', () => {
    render(<TemperatureSelector value={TEMPERATURE_DEFAULT} onChange={vi.fn()} />);
    const thumb = screen.getByRole('slider');
    thumb.focus();
    fireEvent.keyDown(thumb, { key: 'ArrowRight' });
    act(() => vi.advanceTimersByTime(SLIDER_TRACK_DEBOUNCE_MS));
    const [, props] = track.mock.calls[0] as [string, { value: string }];
    expect(['lower', 'default', 'higher']).toContain(props.value);
  });
});
