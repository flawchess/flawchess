/**
 * useSolutionLines: the browser-engine lines of a solution's chips (Phase 249, D-14), shared by
 * Blunder Check's solution and the Reply step of Threat Check's (Phase 282 D-34).
 *
 * The session's grading engine is one shared Worker, so the searches run one after another.
 */

import { useEffect, useState } from 'react';
import type { TrainEngineLine } from '@/hooks/useTrainGradingEngine';
import type { GameMoveLineState } from '@/lib/trainRevealLines';

type StartGameMoveSearch = (fen: string, uci: string) => Promise<TrainEngineLine>;
export type LineStates = Readonly<Record<string, GameMoveLineState>>;

/**
 * Searches each line one after another (the engine is one shared Worker: a second search
 * would stop the first), reporting every result as it lands. A failed search marks only its
 * own chip, and the next one still runs.
 */
async function searchLinesInOrder(
  fen: string,
  ucis: readonly string[],
  search: StartGameMoveSearch,
  onLine: (uci: string, state: GameMoveLineState) => void,
  isCancelled: () => boolean,
): Promise<void> {
  for (const uci of ucis) {
    if (isCancelled()) return;
    let state: GameMoveLineState;
    try {
      state = { status: 'ready', line: await search(fen, uci) };
    } catch {
      state = { status: 'error' };
    }
    if (isCancelled()) return;
    onLine(uci, state);
  }
}

/**
 * The line state per searched first move; a move with no entry yet is still waiting or searching.
 * `settled` is true once every search has ended: the screen's own engine waits for that, so the
 * two never compete. `ucis` and `search` must be referentially stable.
 */
export function useSolutionLines(
  fen: string,
  ucis: readonly string[],
  search: StartGameMoveSearch,
): { lines: LineStates; settled: boolean } {
  const [lines, setLines] = useState<LineStates>({});
  useEffect(() => {
    let cancelled = false;
    void searchLinesInOrder(
      fen,
      ucis,
      search,
      (uci, state) => setLines((previous) => ({ ...previous, [uci]: state })),
      () => cancelled,
    );
    return () => {
      cancelled = true;
    };
  }, [fen, ucis, search]);
  const settled = ucis.every((uci) => {
    const status = lines[uci]?.status;
    return status === 'ready' || status === 'error';
  });
  return { lines, settled };
}
