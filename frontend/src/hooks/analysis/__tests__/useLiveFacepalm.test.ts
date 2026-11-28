// @vitest-environment jsdom
import { describe, expect, it } from 'vitest';
import { renderHook } from '@testing-library/react';

import { withFacepalmMarker } from '@/hooks/analysis/useLiveFacepalm';
import { useAnalysisGemMarkers, type UseAnalysisGemMarkersOptions } from '@/hooks/analysis/useAnalysisGemMarkers';
import type { MoveNode } from '@/hooks/useAnalysisBoard';
import type { LiveMoveFlaw } from '@/hooks/useLiveMoveFlaw';
import type { GameFlawCard } from '@/types/library';

const BLUNDER: LiveMoveFlaw = {
  squareMarkers: [{ square: 'f6', severity: 'blunder' }],
  lastMoveHighlightColor: 'red',
};

describe('withFacepalmMarker', () => {
  it('flags the blunder marker at or above the facepalm cut', () => {
    const shown = withFacepalmMarker(BLUNDER, { score: 0.7, type: 'allowed_loss', typeLine: null });
    expect(shown.squareMarkers).toEqual([{ square: 'f6', severity: 'blunder', facepalm: true }]);
    expect(shown.lastMoveHighlightColor).toBe('red');
  });

  it('returns the live flaw unchanged below the cut or without a score', () => {
    expect(withFacepalmMarker(BLUNDER, { score: 0.69, type: 'missed_win', typeLine: null })).toBe(BLUNDER);
    expect(withFacepalmMarker(BLUNDER, null)).toBe(BLUNDER);
    expect(withFacepalmMarker(BLUNDER, undefined)).toBe(BLUNDER);
  });
});

// Node 2 is a sideline move by White (Black to move in its position).
const SIDELINE: MoveNode = {
  id: 2,
  san: 'Qf6',
  fen: '8/8/5Q2/8/8/8/k6K/8 b - - 1 1',
  from: 'f1',
  to: 'f6',
  parentId: null,
};

function options(overrides: Partial<UseAnalysisGemMarkersOptions>): UseAnalysisGemMarkersOptions {
  return {
    currentNodeId: null,
    mainLine: [],
    nodes: new Map([[SIDELINE.id, SIDELINE]]),
    isGameMode: true,
    gameData: { user_color: 'black' } as GameFlawCard,
    liveFlaw: { squareMarkers: [], lastMoveHighlightColor: undefined },
    liveFlawByNode: new Map([[SIDELINE.id, 'blunder']]),
    liveFacepalmByNode: new Map(),
    gemByNode: new Map(),
    setGemByNode: () => {},
    sweepGemByPly: new Map(),
    storedGemGreatByPly: new Map(),
    gameHasStoredBestMoveData: false,
    fenAtPly: () => null,
    pinnedEloForMover: () => 1500,
    needParentGemGrade: false,
    parentFen: null,
    gemGrading: { gradeMap: new Map(), gradeMapFen: null, isGrading: false },
    maiaCurveByFen: new Map(),
    ...overrides,
  };
}

describe('useAnalysisGemMarkers live facepalm (Phase 266)', () => {
  it('puts score, type and the mover on a scored sideline blunder', () => {
    const { result } = renderHook(() =>
      useAnalysisGemMarkers(
        options({
          liveFacepalmByNode: new Map([[SIDELINE.id, { score: 0.82, type: 'missed_win', typeLine: 'missed_mate' }]]),
        }),
      ),
    );
    expect(result.current.moveListMarkers.get(SIDELINE.id)).toMatchObject({
      severity: 'blunder',
      facepalmScore: 0.82,
      facepalmType: 'missed_win',
      // White moved and the user is Black.
      facepalmByOpponent: true,
      facepalmTypeLine: 'missed_mate',
    });
  });

  it('leaves an unscored blunder and a mistake without facepalm fields', () => {
    const unscored = renderHook(() =>
      useAnalysisGemMarkers(options({ liveFacepalmByNode: new Map([[SIDELINE.id, null]]) })),
    );
    expect(unscored.result.current.moveListMarkers.get(SIDELINE.id)?.facepalmScore).toBeUndefined();
    const mistake = renderHook(() =>
      useAnalysisGemMarkers(
        options({
          liveFlawByNode: new Map([[SIDELINE.id, 'mistake']]),
          liveFacepalmByNode: new Map([[SIDELINE.id, { score: 0.82, type: 'missed_win', typeLine: null }]]),
        }),
      ),
    );
    expect(mistake.result.current.moveListMarkers.get(SIDELINE.id)?.facepalmScore).toBeUndefined();
  });
});
