// @vitest-environment jsdom
/** The Sparring turn of an analysis link (Phase 288 D-75), as `buildSparringTurnAnalysisUrl` writes it. */
import { renderHook } from '@testing-library/react';
import { MemoryRouter } from 'react-router';
import { describe, expect, it } from 'vitest';
import { useAnalysisRouteParams } from '@/hooks/analysis/useAnalysisRouteParams';
import { buildGameAnalysisUrl, buildSparringTurnAnalysisUrl } from '@/lib/analysisUrl';

function paramsOf(url: string) {
  return renderHook(() => useAnalysisRouteParams(), {
    wrapper: ({ children }) => <MemoryRouter initialEntries={[url]}>{children}</MemoryRouter>,
  }).result.current;
}

describe('useAnalysisRouteParams: sparringTurnPly', () => {
  it('reads back the turn the link was built for', () => {
    expect(paramsOf(buildSparringTurnAnalysisUrl(7, 18))).toMatchObject({ gameId: 7, initialPly: 17, sparringTurnPly: 18 });
  });

  it('is null on any other link', () => {
    expect(paramsOf(buildGameAnalysisUrl(7, 17)).sparringTurnPly).toBeNull();
    expect(paramsOf('/analysis?game_id=7&sparring_turn=1').sparringTurnPly).toBeNull();
  });
});
