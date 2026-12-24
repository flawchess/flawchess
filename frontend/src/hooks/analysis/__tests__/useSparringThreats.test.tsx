// @vitest-environment jsdom
/** useSparringThreats (Phase 288 D9, AC-16): stored threats on the game's own moves, nowhere else. */
import type { ReactElement, ReactNode } from 'react';
import { renderHook, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { sparringApi } from '@/api/client';
import { useSparringThreats } from '@/hooks/analysis/useSparringThreats';

vi.mock('@/api/client', () => ({ sparringApi: { getThreats: vi.fn() } }));

function wrapper({ children }: { children: ReactNode }): ReactElement {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}
const NONE = { threats: [], smaller: [] };

afterEach(() => vi.clearAllMocks());

describe('useSparringThreats', () => {
  it('shows a turn’s threats on the position it was asked in, and nothing off the main line', async () => {
    vi.mocked(sparringApi.getThreats).mockResolvedValue({
      turns: [{ ply: 18, threats: ['e5d4'], smaller: ['b8a6'] }],
    });
    const client = new QueryClient();
    const { result, rerender } = renderHook(({ ply }) => useSparringThreats(5, true, ply), {
      initialProps: { ply: 17 },
      wrapper: ({ children }: { children: ReactNode }) => (
        <QueryClientProvider client={client}>{children}</QueryClientProvider>
      ),
    });
    // 18 moves were played: the board shows the position after the move with index 17.
    await waitFor(() => expect(result.current).toEqual({ threats: ['e5d4'], smaller: ['b8a6'] }));
    for (const ply of [16, 18, -1]) {
      rerender({ ply });
      expect(result.current).toEqual(NONE);
    }
    expect(sparringApi.getThreats).toHaveBeenCalledTimes(1);
  });

  it('asks only for bot games', () => {
    renderHook(() => useSparringThreats(5, false, 17), { wrapper });
    renderHook(() => useSparringThreats(null, true, 17), { wrapper });
    expect(sparringApi.getThreats).not.toHaveBeenCalled();
  });
});
