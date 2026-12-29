// @vitest-environment jsdom
/** useResultStage: once the result is open it stays, whatever a refetch brings (Phase 291 review). */
import { act, cleanup, renderHook } from '@testing-library/react';
import { afterEach, expect, it } from 'vitest';
import type { SparringScore } from '@/hooks/useFinishedSparringGame';
import { useResultStage } from '@/hooks/useResultStage';
import type { SparringSummaryResponse } from '@/types/sparring';

afterEach(cleanup);

const GREEN = { rung: 1400, belt: 'green', outcome: 'earned' } as const;
const ready = (summary: Partial<SparringSummaryResponse>): SparringScore => ({
  status: 'ready',
  summary: { pending: 0, belt: null, ...summary } as SparringSummaryResponse,
});
function mount() {
  return renderHook((score: SparringScore) => useResultStage({ isOver: true, isHeld: false, mayEarnBelt: true, score }), {
    initialProps: { status: 'saving' } as SparringScore,
  });
}

it.each([
  ['a win that waited for an older one', ready({})],
  ['a score that could not be read', { status: 'failed' } as SparringScore],
])('keeps the result open when the belt comes later: %s', (_name, first) => {
  const { result, rerender } = mount();
  expect(result.current.stage).toBe('board');
  rerender(first);
  expect(result.current.stage).toBe('result');
  rerender(ready({ belt: GREEN }));
  expect(result.current.stage).toBe('result');
});

it('goes from the board to the belt to the result', () => {
  const { result, rerender } = mount();
  rerender(ready({ belt: GREEN }));
  expect(result.current.stage).toBe('belt');
  act(() => result.current.closeBelt());
  expect(result.current.stage).toBe('result');
});
