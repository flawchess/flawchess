// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { useBoardResize, type UseBoardResizeOptions } from '@/hooks/useBoardResize';

const trackFeatureMock = vi.fn();
vi.mock('@/lib/analytics', () => ({
  trackFeature: (...args: unknown[]) => trackFeatureMock(...args),
}));

let finePointer = true;
vi.mock('@/hooks/useHasFinePointer', () => ({
  useHasFinePointer: () => finePointer,
}));

const OPTIONS: UseBoardResizeOptions = {
  page: 'train',
  fitPx: 728,
  defaultMaxPx: 908,
  minPx: 240,
  chromePx: 28,
  enabled: true,
};

beforeEach(() => {
  finePointer = true;
  trackFeatureMock.mockClear();
  window.localStorage.clear();
});
afterEach(() => {
  window.localStorage.clear();
});

describe('useBoardResize', () => {
  it('is a pass-through below the desktop frame: the fit, no grip (D-09)', () => {
    window.localStorage.setItem('flawchess.boardSize.train', '300');
    const { result } = renderHook(() => useBoardResize({ ...OPTIONS, enabled: false }));
    expect(result.current.columnPx).toBe(728);
    expect(result.current.resize).toBeUndefined();
  });

  it('shows no grip without a fine hovering pointer, but still applies a stored size (D-05)', () => {
    finePointer = false;
    window.localStorage.setItem('flawchess.boardSize.train', '400');
    const { result } = renderHook(() => useBoardResize(OPTIONS));
    expect(result.current.resize).toBeUndefined();
    expect(result.current.columnPx).toBe(428);
  });

  it('gives the grip the board-px range from the floor to the screen fit (AC-3)', () => {
    const { result } = renderHook(() => useBoardResize(OPTIONS));
    expect(result.current.resize?.minPx).toBe(212);
    expect(result.current.resize?.maxPx).toBe(700);
    expect(result.current.columnPx).toBe(728);
    expect(result.current.defaultColumnPx).toBe(728);
  });

  it('resizes live, stores on release with one event, and resets on double-click (AC-4, AC-10)', () => {
    const { result } = renderHook(() => useBoardResize(OPTIONS));
    act(() => result.current.resize?.onResize(500));
    expect(result.current.columnPx).toBe(528);
    expect(window.localStorage.getItem('flawchess.boardSize.train')).toBeNull();
    expect(trackFeatureMock).not.toHaveBeenCalled();

    act(() => result.current.resize?.onResizeEnd(512));
    expect(result.current.columnPx).toBe(540);
    expect(window.localStorage.getItem('flawchess.boardSize.train')).toBe('512');
    expect(trackFeatureMock).toHaveBeenCalledTimes(1);
    expect(trackFeatureMock).toHaveBeenCalledWith('option-change', {
      target: 'board-size',
      value: '500',
      board: 'train',
    });

    act(() => result.current.resize?.onReset());
    expect(result.current.columnPx).toBe(728);
    expect(window.localStorage.getItem('flawchess.boardSize.train')).toBeNull();
    expect(trackFeatureMock).toHaveBeenLastCalledWith('option-change', {
      target: 'board-size',
      value: 'reset',
      board: 'train',
    });
  });

  it('restores the stored size on the next mount, clamped to the current fit (AC-4, AC-5)', () => {
    window.localStorage.setItem('flawchess.boardSize.train', '900');
    const { result, rerender } = renderHook((props: UseBoardResizeOptions) => useBoardResize(props), {
      initialProps: OPTIONS,
    });
    expect(result.current.columnPx).toBe(728);
    rerender({ ...OPTIONS, fitPx: 1200 });
    expect(result.current.columnPx).toBe(928);
  });
});
