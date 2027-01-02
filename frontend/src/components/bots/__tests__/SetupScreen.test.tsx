// @vitest-environment jsdom
/**
 * SetupScreen.tsx tests.
 *
 * @sentry/react is mocked (its ESM module namespace is not configurable, so
 * a real import would break any spying) — mirrors botSetupSettings.test.ts.
 * jsdom supplies a real `localStorage`.
 */
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render as rtlRender, screen, within, type RenderOptions } from '@testing-library/react';

import { SetupScreen } from '../SetupScreen';
import {
  readSetupSettings,
  writeSetupSettings,
  DEFAULT_BOT_SETUP_SETTINGS,
} from '@/lib/botSetupSettings';
import type { ReactElement } from 'react';
import { TooltipProvider } from '@/components/ui/tooltip';

// Radix tooltips need the provider the app mounts once at its root.
const render = (ui: ReactElement, options?: RenderOptions) =>
  rtlRender(ui, { wrapper: TooltipProvider, ...options });

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));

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
  (globalThis as unknown as { ResizeObserver: typeof ResizeObserverStub }).ResizeObserver =
    ResizeObserverStub;
});

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function eloThumb(): HTMLElement {
  return within(screen.getByTestId('setup-elo')).getByRole('slider');
}

describe('SetupScreen — defaults', () => {
  it('mounts with a normalized rating and no saved settings: ELO snaps to the ladder, blend/TC/color are the defaults', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1650} onStart={vi.fn()} />);

    // resolveDefaultBotElo(1650) snaps to 1700 (the pinned rounding).
    expect(screen.getByTestId('analysis-elo-selector-value').textContent).toBe('1700');
    // Default play-style preset is Light (blend 0.05).
    expect(screen.getByTestId('setup-play-style-summary').textContent).toBe(
      'Light — calculates a little',
    );
    expect(screen.getByTestId('setup-play-style-preset-light').getAttribute('aria-pressed')).toBe(
      'true',
    );
    expect(screen.getByTestId('setup-tc-rapid-10-0').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId(`setup-color-${DEFAULT_BOT_SETUP_SETTINGS.colorPreference}`).getAttribute('aria-pressed')).toBe(
      'true',
    );
  });

  it('normalizedRating null (no anchor) falls back to the 1500 default', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={null} onStart={vi.fn()} />);
    expect(screen.getByTestId('analysis-elo-selector-value').textContent).toBe('1500');
  });

  it('the ELO ladder is the full 600-2600 range, not a narrowed band', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1650} onStart={vi.fn()} />);
    const thumb = eloThumb();
    expect(thumb.getAttribute('aria-valuemin')).toBe('600');
    expect(thumb.getAttribute('aria-valuemax')).toBe('2600');
  });
});

describe('SetupScreen — prefill from persisted settings', () => {
  it('every control prefills from a saved settings blob for the same ownerKey, overriding the profile default', () => {
    writeSetupSettings('owner-a', {
      botElo: 1800,
      blend: 0.05,
      baseSeconds: 300,
      incrementSeconds: 3,
      colorPreference: 'black',
    });

    render(<SetupScreen ownerKey="owner-a" normalizedRating={1200} onStart={vi.fn()} />);

    // The saved ELO (1800) wins over the profile-derived default for 1200.
    expect(screen.getByTestId('analysis-elo-selector-value').textContent).toBe('1800');
    expect(screen.getByTestId('setup-play-style-preset-light').getAttribute('aria-pressed')).toBe(
      'true',
    );
    expect(screen.getByTestId('setup-tc-blitz-5-3').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('setup-color-black').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('SetupScreen — Start emits a fully-resolved BotGameSettings', () => {
  it('selecting the 15+10 chip converts to seconds — no "15+10" string ever reaches the emitted object', () => {
    const onStart = vi.fn();
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-tc-rapid-15-10'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(onStart).toHaveBeenCalledTimes(1);
    const emitted = onStart.mock.calls[0]?.[0];
    expect(emitted).toEqual(expect.objectContaining({ baseSeconds: 900, incrementSeconds: 10 }));
    expect(JSON.stringify(emitted)).not.toContain('15+10');
  });

  it('the Human preset makes Start emit blend: 0', () => {
    const onStart = vi.fn();
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-play-style-preset-human'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ blend: 0 }));
  });

  it('the bot may resign by default, and the switch is passed on and remembered', () => {
    const onStart = vi.fn();
    render(<SetupScreen ownerKey="a@b.com" normalizedRating={1500} onStart={onStart} />);
    const resignSwitch = screen.getByTestId('switch-bot-may-resign');
    expect(resignSwitch.getAttribute('aria-checked')).toBe('true');
    fireEvent.click(resignSwitch);
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ botMayResign: false }));
    expect(readSetupSettings('a@b.com')?.botMayResign).toBe(false);
  });
});

describe('SetupScreen — Random resolves to a concrete color at Start', () => {
  it('a Math.random stub < 0.5 resolves to "white"', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0.1);
    const onStart = vi.fn();
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-color-random'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ userColor: 'white' }));
  });

  it('a Math.random stub >= 0.5 resolves to "black"', () => {
    vi.spyOn(Math, 'random').mockReturnValue(0.9);
    const onStart = vi.fn();
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-color-random'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(onStart).toHaveBeenCalledWith(expect.objectContaining({ userColor: 'black' }));
  });

  it('without a stub, the emitted userColor is always "white" or "black", never "random"', () => {
    const onStart = vi.fn();
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-color-random'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    const emitted = onStart.mock.calls[0]?.[0] as { userColor: string };
    expect(['white', 'black']).toContain(emitted.userColor);
  });

  it('persists the UNRESOLVED "random" preference — a returning Random user stays Random', () => {
    const onStart = vi.fn();
    render(<SetupScreen ownerKey="owner-b" normalizedRating={1500} onStart={onStart} />);

    fireEvent.click(screen.getByTestId('setup-color-random'));
    fireEvent.click(screen.getByTestId('btn-start-game'));

    expect(readSetupSettings('owner-b')?.colorPreference).toBe('random');
  });
});

describe('SetupScreen — round-trip prefill', () => {
  it('unmounting and remounting with the same ownerKey prefills every control, including Random staying Random', () => {
    const { unmount } = render(
      <SetupScreen ownerKey="owner-c" normalizedRating={1500} onStart={vi.fn()} />,
    );
    fireEvent.click(screen.getByTestId('setup-tc-classical-30-20'));
    fireEvent.click(screen.getByTestId('btn-start-game'));
    unmount();

    render(<SetupScreen ownerKey="owner-c" normalizedRating={1500} onStart={vi.fn()} />);
    expect(screen.getByTestId('setup-tc-classical-30-20').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('setup-color-random').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('SetupScreen — bottom-nav clearance', () => {
  it('the setup-screen root carries pb-20 sm:pb-4 so the fixed bottom nav never occludes Start', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    const className = screen.getByTestId('setup-screen').className;
    expect(className).toContain('pb-20');
    expect(className).toContain('sm:pb-4');
  });
});

describe('mobile density', () => {
  it('the Start button is h-12 (48px) — the tallest control on the screen', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    expect(screen.getByTestId('btn-start-game').className).toContain('h-12');
  });

  it('a TC chip is h-10 (40px), not h-11 (44px) — the density floor, not the old 44px height', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    const className = screen.getByTestId('setup-tc-rapid-10-0').className;
    expect(className).toContain('h-10');
    expect(className).not.toContain('h-11');
  });

  it('all three TC bucket sub-headers render inline, and all three TC groups survive (not collapsed into one grid)', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    expect(screen.getByText('Blitz')).toBeTruthy();
    expect(screen.getByText('Rapid')).toBeTruthy();
    expect(screen.getByText('Classical')).toBeTruthy();
    expect(screen.getByTestId('setup-tc-blitz-3-0')).toBeTruthy();
    expect(screen.getByTestId('setup-tc-rapid-10-0')).toBeTruthy();
    expect(screen.getByTestId('setup-tc-classical-30-0')).toBeTruthy();
  });
});

// TC and color choices reach window.umami.track; re-picking the active one does not.
describe('SetupScreen feature events', () => {
  const track = vi.fn();

  beforeEach(() => {
    track.mockClear();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/bots');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it('picking a different TC preset sends one bot-tc option-change with the preset label', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    expect(track).not.toHaveBeenCalled();
    fireEvent.click(screen.getByTestId('setup-tc-rapid-15-10'));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', {
      page: 'bots',
      target: 'bot-tc',
      value: '15+10',
    });
  });

  it('re-picking the active TC preset sends nothing', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    fireEvent.click(screen.getByTestId('setup-tc-rapid-10-0'));
    expect(track).not.toHaveBeenCalled();
  });

  it('picking a color sends one bot-color option-change; re-picking it sends nothing', () => {
    render(<SetupScreen ownerKey={null} normalizedRating={1500} onStart={vi.fn()} />);
    fireEvent.click(screen.getByTestId('setup-color-white'));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('option-change', {
      page: 'bots',
      target: 'bot-color',
      value: 'white',
    });
    fireEvent.click(screen.getByTestId('setup-color-white'));
    expect(track).toHaveBeenCalledTimes(1);
  });
});

describe('SetupScreen with a chosen start position (Phase 293)', () => {
  const START = {
    fen: 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3',
    userColor: 'black' as const,
  };

  it('takes color and resign switch from the position and leaves the remembered ones alone', () => {
    const remembered = {
      ...DEFAULT_BOT_SETUP_SETTINGS,
      botElo: 1500,
      colorPreference: 'white' as const,
      botMayResign: true,
    };
    writeSetupSettings('owner', remembered);
    const onStart = vi.fn();
    render(<SetupScreen ownerKey="owner" normalizedRating={null} onStart={onStart} startPosition={START} />);
    expect(screen.getByTestId('setup-color-black').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('switch-bot-may-resign').getAttribute('aria-checked')).toBe('false');
    fireEvent.click(screen.getByTestId('setup-tc-blitz-5-3'));
    fireEvent.click(screen.getByTestId('btn-start-game'));
    expect(onStart.mock.calls[0]?.[0]).toMatchObject({ userColor: 'black', botMayResign: false });
    expect(readSetupSettings('owner')).toEqual({ ...remembered, baseSeconds: 300, incrementSeconds: 3 });
  });
});
