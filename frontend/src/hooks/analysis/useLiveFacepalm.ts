/**
 * useLiveFacepalm: the facepalm score of a blunder tried out in an Analysis sideline (Phase 266).
 *
 * A stored main-line blunder carries its score and type from the server. A sideline blunder is
 * graded live (useLiveMoveFlaw) and so far only said "??". This hook collects the inputs the
 * score needs from what the board already computed (lib/liveFacepalm), asks the server for the
 * score once per (position, move, rating) and exposes the answers per node, so the move list, the
 * board and the strip can show it like a stored blunder.
 *
 * No engine of its own and no extra search: the best line is the parent position's final rank-1
 * line, remembered here while the board sat on the parent; the refutation line is the shown
 * position's final line. With the Maia card off there are no probabilities and the blunder stays
 * unscored.
 *
 * Keyed by position, not by node id (review fix): `loadMainLine` restarts node ids at 0 on every
 * paste or game load, so an id-keyed cache handed one tree's score to another tree's move. The
 * score depends only on the parent position, the move and the pinned rating, so that is the key,
 * and the per-node map is derived from the current tree each render (like gemByNode re-deriving
 * from the FEN caches). Nothing needs resetting when the tree is replaced.
 */

import { useEffect, useMemo, useRef, useState } from 'react';
import * as Sentry from '@sentry/react';

import { libraryApi } from '@/api/client';
import type { MoveNode, NodeId } from '@/hooks/useAnalysisBoard';
import type { LiveMoveFlaw } from '@/hooks/useLiveMoveFlaw';
import type { MoveCurvePoint } from '@/hooks/useMaiaEngine';
import { isFacepalmBlunder } from '@/lib/facepalm';
import { LIVE_EVAL_CACHE_MAX } from '@/lib/gemMove';
import { sideToMoveFromFen, type MoverColor } from '@/lib/liveFlaw';
import { buildLiveFacepalmRequest, type LiveFacepalm } from '@/lib/liveFacepalm';

export interface UseLiveFacepalmOptions {
  /** True when the current node's move is a live-graded blunder (never a stored one). */
  isLiveBlunder: boolean;
  currentNodeId: NodeId | null;
  nodes: Map<NodeId, MoveNode>;
  /** FEN of the position before the first move of the tree. */
  rootFen: string;
  /** FEN before the current move; null at the root. */
  parentFen: string | null;
  /** FEN of the shown position. */
  position: string;
  /**
   * Rank-1 engine line (UCI) of the shown position once its search has FINISHED and belongs to
   * `position`; undefined while searching or with the engine off. A mid-search line can be one
   * move long, which leaves the score unscored or reads a missed win as zero.
   */
  completedPv: readonly string[] | undefined;
  /** Complete Maia curves by FEN (Analysis.tsx's retention cache). */
  maiaCurveByFen: Map<string, MoveCurvePoint[]>;
  pinnedEloForMover: (mover: MoverColor) => number;
}

/**
 * The live flaw with the "???" flag on its blunder marker when the node's score reaches the
 * facepalm cut (266 D-03), so the board draws the same glyph as for a stored facepalm blunder.
 * Returns the input unchanged otherwise (stable ref).
 */
export function withFacepalmMarker(liveFlaw: LiveMoveFlaw, entry: LiveFacepalm | null | undefined): LiveMoveFlaw {
  if (entry == null || !isFacepalmBlunder(entry.score)) return liveFlaw;
  return {
    ...liveFlaw,
    squareMarkers: liveFlaw.squareMarkers.map((marker) =>
      marker.severity === 'blunder' ? { ...marker, facepalm: true } : marker,
    ),
  };
}

/** What a score depends on: the position before the move, the move and the rating it is read at. */
function scoreKey(parentFen: string, san: string, elo: number): string {
  return `${parentFen}|${san}|${elo}`;
}

/** Inserts into a FIFO-capped map (Map keeps insertion order). */
function setCapped<K, V>(map: Map<K, V>, key: K, value: V): void {
  map.set(key, value);
  if (map.size > LIVE_EVAL_CACHE_MAX) {
    const oldest = map.keys().next().value;
    if (oldest !== undefined) map.delete(oldest);
  }
}

/** The score key of a node in the current tree, or null for a node whose parent is gone. */
function nodeScoreKey(
  node: MoveNode,
  nodes: Map<NodeId, MoveNode>,
  rootFen: string,
  pinnedEloForMover: (mover: MoverColor) => number,
): string | null {
  const parentFen = node.parentId === null ? rootFen : nodes.get(node.parentId)?.fen;
  if (parentFen === undefined) return null;
  return scoreKey(parentFen, node.san, pinnedEloForMover(sideToMoveFromFen(parentFen)));
}

export function useLiveFacepalm(options: UseLiveFacepalmOptions): Map<NodeId, LiveFacepalm | null> {
  const {
    isLiveBlunder,
    currentNodeId,
    nodes,
    rootFen,
    parentFen,
    position,
    completedPv,
    maiaCurveByFen,
    pinnedEloForMover,
  } = options;

  // Answers by score key; null = asked, not scorable (or the request failed, D-10).
  const [scoreByKey, setScoreByKey] = useState<Map<string, LiveFacepalm | null>>(() => new Map());
  // Every position's final line, kept while the board sits on it: it is the BEST line of
  // whatever move is played from there next. A ref: only the request effect below reads it.
  const pvByFenRef = useRef<Map<string, readonly string[]>>(new Map());
  // Keys already asked about (answered or in flight): one request per key, never a retry.
  // Capped like the answers, so an evicted answer can be asked for again.
  const requestedRef = useRef<Map<string, true>>(new Map());

  useEffect(() => {
    if (completedPv === undefined || completedPv.length === 0) return;
    setCapped(pvByFenRef.current, position, completedPv);
  }, [position, completedPv]);

  useEffect(() => {
    if (!isLiveBlunder || currentNodeId === null || parentFen === null) return;
    const node = nodes.get(currentNodeId);
    if (node === undefined) return;
    const pinnedElo = pinnedEloForMover(sideToMoveFromFen(parentFen));
    const key = scoreKey(parentFen, node.san, pinnedElo);
    if (requestedRef.current.has(key)) return;
    const request = buildLiveFacepalmRequest({
      parentFen,
      childFen: position,
      played: node,
      parentPv: pvByFenRef.current.get(parentFen),
      childPv: completedPv,
      parentCurve: maiaCurveByFen.get(parentFen),
      childCurve: maiaCurveByFen.get(position),
      pinnedElo,
    });
    if (request === null) return; // an input is still on its way; a later render retries
    setCapped(requestedRef.current, key, true);
    const store = (entry: LiveFacepalm | null): void => {
      setScoreByKey((prev) => {
        const next = new Map(prev);
        setCapped(next, key, entry);
        return next;
      });
    };
    libraryApi
      .postFacepalmScore(request)
      .then((response) => {
        const { facepalm_score: score, facepalm_type: type, type_line: typeLine } = response;
        store(score !== null && type !== null ? { score, type, typeLine } : null);
      })
      .catch((error: unknown) => {
        // A manual call outside TanStack Query, so it is captured here. The blunder stays a
        // plain "??" and the same move from the same position is not asked about again.
        Sentry.captureException(error, { tags: { source: 'live-facepalm' } });
        store(null);
      });
  }, [isLiveBlunder, currentNodeId, nodes, parentFen, position, completedPv, maiaCurveByFen, pinnedEloForMover]);

  // The answers for the nodes of the CURRENT tree.
  return useMemo(() => {
    const byNode = new Map<NodeId, LiveFacepalm | null>();
    if (scoreByKey.size === 0) return byNode;
    for (const node of nodes.values()) {
      const key = nodeScoreKey(node, nodes, rootFen, pinnedEloForMover);
      if (key === null) continue;
      const entry = scoreByKey.get(key);
      if (entry !== undefined) byNode.set(node.id, entry);
    }
    return byNode;
  }, [scoreByKey, nodes, rootFen, pinnedEloForMover]);
}
