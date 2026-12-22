// @vitest-environment jsdom
/**
 * SettingsPanel.test.tsx: the panel contract, including the
 * legacy persisted mute value and the Umami once-per-real-change rule.
 */
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { SettingsPanel } from '@/components/settings/SettingsPanel';
import {
  BOARD_ARROW_STORAGE_KEYS,
  ENGINE_TOGGLE_STORAGE_KEYS,
  JUMP_OWN_MOVES_STORAGE_KEY,
  SETTINGS_STORAGE_KEYS,
} from '@/lib/engineSettings';
import { applyTheme, setTheme, THEME_STORAGE_KEY } from '@/lib/appTheme';
import { MUTE_KEY } from '@/lib/sounds';

const { trackEventMock, trackFeatureMock } = vi.hoisted(() => ({
  trackEventMock: vi.fn(),
  trackFeatureMock: vi.fn(),
}));
vi.mock('@/lib/analytics', () => ({
  trackEvent: trackEventMock,
  trackFeature: trackFeatureMock,
  onOff: (on: boolean) => (on ? 'on' : 'off'),
}));

// The real card needs a QueryClientProvider; this suite renders the panel bare.
vi.mock('@/components/feature-route/ThemesRouteStop', () => ({ ThemesRouteStop: () => null }));
vi.mock('@/components/settings/LeaderboardPrivacyCard', () => ({
  LeaderboardPrivacyCard: () => <section data-testid="settings-section-privacy" />,
}));
vi.mock('@/components/settings/BotGamesCard', () => ({
  BotGamesCard: () => <section data-testid="settings-section-bot-games" />,
}));
// The admin flag gates the threat-arrows row (Phase 282 D-50); bare render, no QueryClientProvider.
const { profileMock } = vi.hoisted(() => ({
  profileMock: { data: undefined as { beta_enabled: boolean; is_superuser: boolean } | undefined },
}));
vi.mock('@/hooks/useUserProfile', () => ({ useUserProfile: () => profileMock }));

beforeEach(() => {
  trackEventMock.mockClear();
  profileMock.data = undefined;
});

afterEach(() => {
  cleanup();
  localStorage.clear();
  applyTheme();
});

describe('SettingsPanel layout', () => {
  it('renders the sections in order Theme, Sound, Board, Stockfish, FlawChess engine, Jump, Privacy', () => {
    render(<SettingsPanel />);
    const sound = screen.getByTestId('settings-section-sound');
    const board = screen.getByTestId('settings-section-board');
    const fc = screen.getByTestId('settings-section-flawchess');
    const sf = screen.getByTestId('settings-section-stockfish');
    const follows = (a: HTMLElement, b: HTMLElement): boolean =>
      Boolean(a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING);
    expect(follows(screen.getByTestId('settings-section-theme'), sound)).toBe(true);
    expect(follows(sound, board)).toBe(true);
    expect(follows(board, sf)).toBe(true);
    expect(follows(sf, fc)).toBe(true);
    const jump = screen.getByTestId('settings-section-jump');
    expect(follows(fc, jump)).toBe(true);
    expect(follows(jump, screen.getByTestId('settings-section-privacy'))).toBe(true);
    expect(screen.queryByRole('button', { name: /save/i })).toBeNull();
  });

  it('places the Reset button last, after the Privacy section', () => {
    render(<SettingsPanel />);
    const reset = screen.getByTestId('btn-settings-reset');
    const privacy = screen.getByTestId('settings-section-privacy');
    expect(Boolean(privacy.compareDocumentPosition(reset) & Node.DOCUMENT_POSITION_FOLLOWING)).toBe(
      true,
    );
  });

  it('keeps Reset disabled at default display settings while the Privacy section is present', () => {
    render(<SettingsPanel />);
    expect(screen.getByTestId('settings-section-privacy')).not.toBeNull();
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(true);
  });

  it('offers line buttons 1..5 and arrow buttons 0..3 for both engines', () => {
    render(<SettingsPanel />);
    for (const prefix of ['settings-fc', 'settings-sf']) {
      [1, 2, 3, 4, 5].forEach((n) => expect(screen.getByTestId(`${prefix}-lines-${n}`)).toBeTruthy());
      expect(screen.queryByTestId(`${prefix}-lines-0`)).toBeNull();
      [0, 1, 2, 3].forEach((n) => expect(screen.getByTestId(`${prefix}-arrows-${n}`)).toBeTruthy());
      expect(screen.queryByTestId(`${prefix}-arrows-4`)).toBeNull();
    }
  });
});

describe('Theme picker', () => {
  it('defaults to classic; a pick is applied, persisted and evented once, a re-tap does nothing', () => {
    render(<SettingsPanel />);
    expect(screen.getByTestId('settings-theme-classic').getAttribute('data-state')).toBe('on');

    const chessClock = screen.getByTestId('settings-theme-chess-clock');
    fireEvent.click(chessClock);
    fireEvent.click(chessClock);
    expect(chessClock.getAttribute('data-state')).toBe('on');
    expect(document.documentElement.dataset.theme).toBe('chess-clock');
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe('chess-clock');
    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(trackEventMock).toHaveBeenCalledWith('settings-change', { setting: 'theme', value: 'chess-clock' });

    // Exile opens through a portal animation; without the View Transitions API it applies at once.
    fireEvent.click(screen.getByTestId('settings-theme-exile'));
    expect(document.documentElement.dataset.theme).toBe('exile');
    expect(trackEventMock).toHaveBeenCalledWith('settings-change', { setting: 'theme', value: 'exile' });
  });

  it('counts as a change for Reset, which returns to classic', () => {
    setTheme('chess-clock');
    render(<SettingsPanel />);
    const reset = screen.getByTestId('btn-settings-reset') as HTMLButtonElement;
    expect(reset.disabled).toBe(false);
    fireEvent.click(reset);
    expect(document.documentElement.dataset.theme).toBe('classic');
    expect(reset.disabled).toBe(true);
  });
});

describe('Sound switch (legacy mute key)', () => {
  it('reads a pre-set muted value as off, and toggles the locked key', () => {
    localStorage.setItem(MUTE_KEY, '1');
    render(<SettingsPanel />);
    const sw = screen.getByTestId('settings-sound-switch');
    expect(sw.getAttribute('aria-checked')).toBe('false');

    fireEvent.click(sw);
    expect(localStorage.getItem(MUTE_KEY)).toBe('0');
    expect(trackEventMock).toHaveBeenCalledWith('settings-change', { setting: 'sound', value: 'on' });

    fireEvent.click(sw);
    expect(localStorage.getItem(MUTE_KEY)).toBe('1');
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'sound', value: 'off' });
  });
});

describe('Stockfish switch', () => {
  it('sits in the Stockfish section, defaults to on, and persists each toggle with the engine toggle event', () => {
    trackFeatureMock.mockClear();
    render(<SettingsPanel />);
    const sw = within(screen.getByTestId('settings-section-stockfish')).getByTestId('settings-stockfish-switch');
    expect(sw.getAttribute('aria-checked')).toBe('true');

    fireEvent.click(sw);
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.stockfish)).toBe('0');
    expect(sw.getAttribute('aria-checked')).toBe('false');
    // Same event as the analysis strip's old header switch, so the Umami history continues.
    expect(trackFeatureMock).toHaveBeenLastCalledWith('toggle', { target: 'engine-stockfish', value: 'off' });

    fireEvent.click(sw);
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.stockfish)).toBe('1');
    expect(trackFeatureMock).toHaveBeenCalledTimes(2);
    expect(trackFeatureMock).toHaveBeenLastCalledWith('toggle', { target: 'engine-stockfish', value: 'on' });
  });

  it('stays out of Reset to defaults', () => {
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.stockfish, '0');
    render(<SettingsPanel />);
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(true);
  });
});

describe('Maia and FlawChess switches', () => {
  it.each([
    ['settings-section-maia', 'settings-maia-switch', 'maia', 'engine-maia'],
    ['settings-section-flawchess', 'settings-flawchess-switch', 'flawChess', 'engine-flawchess'],
  ] as const)('%s holds %s, persisting each toggle with the old header event', (section, testId, key, target) => {
    trackFeatureMock.mockClear();
    render(<SettingsPanel />);
    const sw = within(screen.getByTestId(section)).getByTestId(testId);
    expect(sw.getAttribute('aria-checked')).toBe('true');

    fireEvent.click(sw);
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS[key])).toBe('0');
    expect(trackFeatureMock).toHaveBeenLastCalledWith('toggle', { target, value: 'off' });

    fireEvent.click(sw);
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS[key])).toBe('1');
    expect(trackFeatureMock).toHaveBeenCalledTimes(2);
    expect(trackFeatureMock).toHaveBeenLastCalledWith('toggle', { target, value: 'on' });
  });
});

describe('Jump button switch', () => {
  it('defaults to off with empty storage', () => {
    render(<SettingsPanel />);
    expect(screen.getByTestId('settings-jump-own-moves-switch').getAttribute('aria-checked')).toBe('false');
  });

  it('reads a stored 1 as on', () => {
    localStorage.setItem(JUMP_OWN_MOVES_STORAGE_KEY, '1');
    render(<SettingsPanel />);
    expect(screen.getByTestId('settings-jump-own-moves-switch').getAttribute('aria-checked')).toBe('true');
  });

  it('persists each toggle and fires one settings-change event per change', () => {
    render(<SettingsPanel />);
    const sw = screen.getByTestId('settings-jump-own-moves-switch');

    fireEvent.click(sw);
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBe('1');
    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'jumpOwnMoves', value: 'on' });

    fireEvent.click(sw);
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBe('0');
    expect(trackEventMock).toHaveBeenCalledTimes(2);
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'jumpOwnMoves', value: 'off' });
  });
});

describe('Board arrow switches', () => {
  it('sit in the Board section: next move off, best move on by default', () => {
    render(<SettingsPanel />);
    const board = within(screen.getByTestId('settings-section-board'));
    expect(board.getByText('Board')).toBeTruthy();
    expect(board.getByTestId('settings-next-move-arrow-switch').getAttribute('aria-checked')).toBe('false');
    expect(board.getByTestId('settings-best-move-arrow-switch').getAttribute('aria-checked')).toBe('true');
    expect(board.getByLabelText('Next move arrow')).toBeTruthy();
    expect(board.getByLabelText('Best move arrow')).toBeTruthy();
  });

  it('read stored values', () => {
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.nextMoveArrow, '1');
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow, '0');
    render(<SettingsPanel />);
    expect(screen.getByTestId('settings-next-move-arrow-switch').getAttribute('aria-checked')).toBe('true');
    expect(screen.getByTestId('settings-best-move-arrow-switch').getAttribute('aria-checked')).toBe('false');
  });

  it('persist each toggle and fire one settings-change event per change', () => {
    render(<SettingsPanel />);
    fireEvent.click(screen.getByTestId('settings-next-move-arrow-switch'));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.nextMoveArrow)).toBe('1');
    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'nextMoveArrow', value: 'on' });

    fireEvent.click(screen.getByTestId('settings-best-move-arrow-switch'));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow)).toBe('0');
    expect(trackEventMock).toHaveBeenCalledTimes(2);
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'bestMoveArrow', value: 'off' });
  });

  it('count as a change for Reset, which restores both defaults', () => {
    render(<SettingsPanel />);
    const reset = screen.getByTestId('btn-settings-reset') as HTMLButtonElement;
    expect(reset.disabled).toBe(true);
    fireEvent.click(screen.getByTestId('settings-best-move-arrow-switch'));
    expect(reset.disabled).toBe(false);
    fireEvent.click(screen.getByTestId('settings-next-move-arrow-switch'));
    fireEvent.click(reset);
    expect(screen.getByTestId('settings-next-move-arrow-switch').getAttribute('aria-checked')).toBe('false');
    expect(screen.getByTestId('settings-best-move-arrow-switch').getAttribute('aria-checked')).toBe('true');
    expect(reset.disabled).toBe(true);
  });

  it('hides the threat arrows from everyone but admins, beta testers included (282 D-50)', () => {
    profileMock.data = { beta_enabled: true, is_superuser: false };
    // Switched on while they were a beta feature: the hidden switch does not light up Reset.
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.threatArrows, '1');
    render(<SettingsPanel />);
    expect(screen.queryByTestId('settings-threat-arrows-switch')).toBeNull();
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(true);
  });

  it('shows admins the threat arrows, off by default, persisted, evented and reset (D-68)', () => {
    profileMock.data = { beta_enabled: false, is_superuser: true };
    render(<SettingsPanel />);
    const board = within(screen.getByTestId('settings-section-board'));
    const threat = board.getByTestId('settings-threat-arrows-switch');
    expect(threat.getAttribute('aria-checked')).toBe('false');
    expect(board.getByLabelText('Threat arrows')).toBeTruthy();
    const reset = screen.getByTestId('btn-settings-reset') as HTMLButtonElement;
    expect(reset.disabled).toBe(true);
    fireEvent.click(threat);
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.threatArrows)).toBe('1');
    expect(trackEventMock).toHaveBeenLastCalledWith('settings-change', { setting: 'threatArrows', value: 'on' });
    expect(reset.disabled).toBe(false);
    fireEvent.click(reset);
    expect(screen.getByTestId('settings-threat-arrows-switch').getAttribute('aria-checked')).toBe('false');
    expect(reset.disabled).toBe(true);
  });
});

describe('count controls', () => {
  it('persists a change and fires settings-change exactly once; a re-tap does nothing', () => {
    render(<SettingsPanel />);
    fireEvent.click(screen.getByTestId('settings-fc-arrows-3'));
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.fcArrows)).toBe('3');
    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(trackEventMock).toHaveBeenCalledWith('settings-change', { setting: 'fcArrows', value: '3' });

    // Re-tap the active item: Radix emits '' and the guard swallows it.
    localStorage.removeItem(SETTINGS_STORAGE_KEYS.fcArrows);
    fireEvent.click(screen.getByTestId('settings-fc-arrows-3'));
    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.fcArrows)).toBeNull();
  });

  it('does not fire when tapping the already-default value', () => {
    render(<SettingsPanel />);
    fireEvent.click(screen.getByTestId('settings-sf-lines-2'));
    expect(trackEventMock).not.toHaveBeenCalled();
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.sfLines)).toBeNull();
  });
});

describe('Reset to defaults', () => {
  it('is disabled at defaults, enabled after a change, and restores everything with one event', () => {
    localStorage.setItem(MUTE_KEY, '1');
    render(<SettingsPanel />);
    const reset = screen.getByTestId('btn-settings-reset') as HTMLButtonElement;
    // Muted counts as a change from defaults.
    expect(reset.disabled).toBe(false);

    fireEvent.click(screen.getByTestId('settings-sf-lines-5'));
    fireEvent.click(screen.getByTestId('settings-fc-arrows-0'));
    trackEventMock.mockClear();

    fireEvent.click(reset);

    expect(trackEventMock).toHaveBeenCalledTimes(1);
    expect(trackEventMock).toHaveBeenCalledWith('settings-reset');
    expect(screen.getByTestId('settings-fc-lines-2').getAttribute('data-state')).toBe('on');
    expect(screen.getByTestId('settings-fc-arrows-1').getAttribute('data-state')).toBe('on');
    expect(screen.getByTestId('settings-sf-lines-2').getAttribute('data-state')).toBe('on');
    expect(screen.getByTestId('settings-sf-arrows-2').getAttribute('data-state')).toBe('on');
    expect(screen.getByTestId('settings-sound-switch').getAttribute('aria-checked')).toBe('true');
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(true);
  });

  it('enables Reset while the Jump switch is on and turns it back off', () => {
    render(<SettingsPanel />);
    const reset = screen.getByTestId('btn-settings-reset') as HTMLButtonElement;
    expect(reset.disabled).toBe(true);

    fireEvent.click(screen.getByTestId('settings-jump-own-moves-switch'));
    expect(reset.disabled).toBe(false);

    fireEvent.click(reset);
    expect(screen.getByTestId('settings-jump-own-moves-switch').getAttribute('aria-checked')).toBe('false');
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBeNull();
    expect(reset.disabled).toBe(true);
  });

  it('is disabled with an untouched store', () => {
    render(<SettingsPanel />);
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(true);
    fireEvent.click(screen.getByTestId('settings-sf-arrows-3'));
    expect((screen.getByTestId('btn-settings-reset') as HTMLButtonElement).disabled).toBe(false);
  });
});
