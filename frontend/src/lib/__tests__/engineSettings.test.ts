// @vitest-environment jsdom
/**
 * engineSettings.test.ts: store contract. Defaults with empty storage,
 * round trip with subscriber re-render, tamper-safe reads,
 * invalid writes refused, and reset of the panel settings.
 */
import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';

import {
  BOARD_ARROW_STORAGE_KEYS,
  DEFAULT_BOARD_ARROWS,
  ENGINE_TOGGLE_STORAGE_KEYS,
  JUMP_OWN_MOVES_STORAGE_KEY,
  resetAllSettings,
  setBoardArrow,
  setCountSetting,
  setEngineToggle,
  setJumpOwnMovesOnly,
  SETTINGS_STORAGE_KEYS,
  useBoardArrowSettings,
  useEngineDisplaySettings,
  useEngineToggles,
  useJumpOwnMovesOnly,
} from '@/lib/engineSettings';
import { MUTE_KEY, setMuted, useMuted } from '@/lib/sounds';

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('useEngineDisplaySettings', () => {
  it('returns the locked defaults with empty localStorage', () => {
    const { result } = renderHook(() => useEngineDisplaySettings());
    expect(result.current).toEqual({ fcLines: 2, fcArrows: 1, sfLines: 2, sfArrows: 2 });
  });

  it('round-trips setCountSetting and re-renders a mounted subscriber', () => {
    const { result } = renderHook(() => useEngineDisplaySettings());
    act(() => setCountSetting('sfLines', 4));
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.sfLines)).toBe('4');
    expect(result.current.sfLines).toBe(4);
  });

  it.each(['0', '6', '2.5', 'abc', '', '-1'])('reads stored %j for fcLines as the default', (raw) => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.fcLines, raw);
    const { result } = renderHook(() => useEngineDisplaySettings());
    expect(result.current.fcLines).toBe(2);
  });

  it.each(['0', '6', '2.5', 'abc', '', '-1'])('reads stored %j for sfLines as the default', (raw) => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfLines, raw);
    const { result } = renderHook(() => useEngineDisplaySettings());
    expect(result.current.sfLines).toBe(2);
  });

  it('accepts 0 as a valid arrow count and rejects out-of-range arrow values', () => {
    localStorage.setItem(SETTINGS_STORAGE_KEYS.sfArrows, '0');
    localStorage.setItem(SETTINGS_STORAGE_KEYS.fcArrows, '4');
    const { result } = renderHook(() => useEngineDisplaySettings());
    expect(result.current.sfArrows).toBe(0);
    expect(result.current.fcArrows).toBe(1);
  });

  it('yields the defaults when localStorage.getItem throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('denied');
    });
    const { result } = renderHook(() => useEngineDisplaySettings());
    expect(result.current).toEqual({ fcLines: 2, fcArrows: 1, sfLines: 2, sfArrows: 2 });
  });
});

describe('setCountSetting', () => {
  it('ignores invalid values without writing', () => {
    setCountSetting('fcArrows', 4);
    setCountSetting('sfLines', 0);
    setCountSetting('sfLines', 2.5);
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.fcArrows)).toBeNull();
    expect(localStorage.getItem(SETTINGS_STORAGE_KEYS.sfLines)).toBeNull();
  });

  it('does not throw when localStorage.setItem throws', () => {
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota');
    });
    expect(() => setCountSetting('fcLines', 3)).not.toThrow();
  });
});

describe('resetAllSettings', () => {
  it('removes the four count keys and unmutes sound', () => {
    setCountSetting('fcLines', 5);
    setCountSetting('fcArrows', 3);
    setCountSetting('sfLines', 4);
    setCountSetting('sfArrows', 0);
    setMuted(true);
    expect(localStorage.getItem(MUTE_KEY)).toBe('1');

    const settings = renderHook(() => useEngineDisplaySettings());
    const muted = renderHook(() => useMuted());
    expect(muted.result.current).toBe(true);

    act(() => resetAllSettings());

    Object.values(SETTINGS_STORAGE_KEYS).forEach((key) => {
      expect(localStorage.getItem(key)).toBeNull();
    });
    expect(settings.result.current).toEqual({ fcLines: 2, fcArrows: 1, sfLines: 2, sfArrows: 2 });
    expect(muted.result.current).toBe(false);
  });
});

describe('useEngineToggles / setEngineToggle', () => {
  it('defaults all three engines ON with empty storage', () => {
    const { result } = renderHook(() => useEngineToggles());
    expect(result.current).toEqual({ stockfish: true, maia: true, flawChess: true });
  });

  it('persists off as 0 and on as 1 and re-renders a mounted subscriber', () => {
    const { result } = renderHook(() => useEngineToggles());
    act(() => setEngineToggle('maia', false));
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.maia)).toBe('0');
    expect(result.current.maia).toBe(false);
    expect(result.current.stockfish).toBe(true);
    act(() => setEngineToggle('maia', true));
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.maia)).toBe('1');
    expect(result.current.maia).toBe(true);
  });

  it.each(['false', '', 'off', '2', '1'])('reads tampered or on value %j as ON', (raw) => {
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.stockfish, raw);
    const { result } = renderHook(() => useEngineToggles());
    expect(result.current.stockfish).toBe(true);
  });

  it('reads exactly 0 as OFF', () => {
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.flawChess, '0');
    const { result } = renderHook(() => useEngineToggles());
    expect(result.current.flawChess).toBe(false);
  });

  it('keeps the switch working for the session when storage writes throw', () => {
    const { result } = renderHook(() => useEngineToggles());
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    act(() => setEngineToggle('flawChess', false));
    expect(result.current.flawChess).toBe(false);
    spy.mockRestore();
    act(() => setEngineToggle('flawChess', true));
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.flawChess)).toBe('1');
    expect(result.current.flawChess).toBe(true);
  });

  it('is not touched by resetAllSettings', () => {
    localStorage.setItem(ENGINE_TOGGLE_STORAGE_KEYS.maia, '0');
    act(() => resetAllSettings());
    expect(localStorage.getItem(ENGINE_TOGGLE_STORAGE_KEYS.maia)).toBe('0');
    const { result } = renderHook(() => useEngineToggles());
    expect(result.current.maia).toBe(false);
  });
});

describe('useJumpOwnMovesOnly / setJumpOwnMovesOnly', () => {
  it('defaults OFF with empty storage', () => {
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    expect(result.current).toBe(false);
  });

  it('persists on as 1 and off as 0 and re-renders a mounted subscriber', () => {
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    act(() => setJumpOwnMovesOnly(true));
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBe('1');
    expect(result.current).toBe(true);
    act(() => setJumpOwnMovesOnly(false));
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBe('0');
    expect(result.current).toBe(false);
  });

  it.each(['true', 'yes', '', '0', '2'])('reads tampered or off value %j as OFF', (raw) => {
    localStorage.setItem(JUMP_OWN_MOVES_STORAGE_KEY, raw);
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    expect(result.current).toBe(false);
  });

  it('reads exactly 1 as ON', () => {
    localStorage.setItem(JUMP_OWN_MOVES_STORAGE_KEY, '1');
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    expect(result.current).toBe(true);
  });

  it('keeps the chosen value for the session when storage writes throw', () => {
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    act(() => setJumpOwnMovesOnly(true));
    expect(result.current).toBe(true);
    spy.mockRestore();
    // A later successful write clears the override and storage is the truth again.
    act(() => setJumpOwnMovesOnly(false));
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBe('0');
    expect(result.current).toBe(false);
  });

  it('reads OFF when localStorage.getItem throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    expect(result.current).toBe(false);
  });

  it('is cleared by resetAllSettings, including a session override', () => {
    const { result } = renderHook(() => useJumpOwnMovesOnly());
    act(() => setJumpOwnMovesOnly(true));
    expect(result.current).toBe(true);
    act(() => resetAllSettings());
    expect(localStorage.getItem(JUMP_OWN_MOVES_STORAGE_KEY)).toBeNull();
    expect(result.current).toBe(false);

    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    act(() => setJumpOwnMovesOnly(true));
    spy.mockRestore();
    expect(result.current).toBe(true);
    act(() => resetAllSettings());
    expect(result.current).toBe(false);
  });
});

describe('useBoardArrowSettings / setBoardArrow', () => {
  it('defaults: the next-move arrow OFF, the best-move arrow ON, the threat arrows OFF', () => {
    const defaults = { nextMoveArrow: false, bestMoveArrow: true, threatArrows: false };
    expect(DEFAULT_BOARD_ARROWS).toEqual(defaults);
    const { result } = renderHook(() => useBoardArrowSettings());
    expect(result.current).toEqual(defaults);
  });

  it('persists on as 1 and off as 0, one key per arrow, and re-renders a mounted subscriber', () => {
    const { result } = renderHook(() => useBoardArrowSettings());
    act(() => setBoardArrow('nextMoveArrow', true));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.nextMoveArrow)).toBe('1');
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow)).toBeNull();
    expect(result.current).toEqual({ nextMoveArrow: true, bestMoveArrow: true, threatArrows: false });
    act(() => setBoardArrow('bestMoveArrow', false));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow)).toBe('0');
    expect(result.current).toEqual({ nextMoveArrow: true, bestMoveArrow: false, threatArrows: false });
    act(() => setBoardArrow('threatArrows', true));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.threatArrows)).toBe('1');
    expect(result.current).toEqual({ nextMoveArrow: true, bestMoveArrow: false, threatArrows: true });
  });

  it.each(['true', 'yes', '', '2'])('reads tampered value %j as each arrow\'s default', (raw) => {
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.nextMoveArrow, raw);
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow, raw);
    localStorage.setItem(BOARD_ARROW_STORAGE_KEYS.threatArrows, raw);
    const { result } = renderHook(() => useBoardArrowSettings());
    expect(result.current).toEqual(DEFAULT_BOARD_ARROWS);
  });

  it('keeps the chosen value for the session when storage writes throw', () => {
    const { result } = renderHook(() => useBoardArrowSettings());
    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    act(() => setBoardArrow('bestMoveArrow', false));
    expect(result.current.bestMoveArrow).toBe(false);
    spy.mockRestore();
    act(() => setBoardArrow('bestMoveArrow', true));
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow)).toBe('1');
    expect(result.current.bestMoveArrow).toBe(true);
  });

  it('reads the defaults when localStorage.getItem throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('SecurityError');
    });
    const { result } = renderHook(() => useBoardArrowSettings());
    expect(result.current).toEqual(DEFAULT_BOARD_ARROWS);
  });

  it('is restored by resetAllSettings, including a session override', () => {
    const { result } = renderHook(() => useBoardArrowSettings());
    act(() => setBoardArrow('nextMoveArrow', true));
    act(() => setBoardArrow('bestMoveArrow', false));
    act(() => setBoardArrow('threatArrows', true));
    act(() => resetAllSettings());
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.threatArrows)).toBeNull();
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.nextMoveArrow)).toBeNull();
    expect(localStorage.getItem(BOARD_ARROW_STORAGE_KEYS.bestMoveArrow)).toBeNull();
    expect(result.current).toEqual(DEFAULT_BOARD_ARROWS);

    const spy = vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('QuotaExceededError');
    });
    act(() => setBoardArrow('bestMoveArrow', false));
    spy.mockRestore();
    expect(result.current.bestMoveArrow).toBe(false);
    act(() => resetAllSettings());
    expect(result.current).toEqual(DEFAULT_BOARD_ARROWS);
  });
});
