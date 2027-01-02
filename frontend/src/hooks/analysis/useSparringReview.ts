/**
 * useSparringReview: the turns of a Sparring game on the analysis board (Phase 288 D9, D-70 to D-75).
 * During the game the coach only says right or wrong, so this is where a missed threat shows and
 * where the points went.
 *
 * - The threats of a turn, and the player's own arrow when it was wrong, on the position the
 *   questions were asked in. No new searches: a position without a stored grade and every variation
 *   stay without arrows.
 * - A scored turn's breakdown in the move info strip while its position is on the board, in the place
 *   of the bot's move. A bot's mistake with Best and Punish, or an opened line, goes first (D-72).
 * - A points chip per scored turn, on the player's move in the move list. Hovering it shows the
 *   turn's breakdown whatever the strip has, a click also opens the position before the move.
 * - The player's disagreement with a turn that lost points (Phase 292), next to its breakdown.
 * - The score of the whole game, for the Stats tab (D-78).
 *
 * For a regular bot game the server answers with an empty list.
 */

import { useCallback, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { sparringApi } from '@/api/client';
import { refetchWhilePending } from '@/hooks/useSparring';
import type { MoveNode, NodeId } from '@/hooks/useAnalysisBoard';
import type { PositionThreats } from '@/hooks/analysis/usePositionThreats';
import { trackFeature } from '@/lib/analytics';
import type { DisagreeReason, DisagreeReportData } from '@/types/disagreeReport';
import { moveLabel } from '@/lib/moveNumberLabel';
import { reviewParts } from '@/lib/sparringReview';
import type { TurnBreakdown } from '@/lib/sparringReview';
import type { SparringPoints, SparringReviewResponse, SparringScoreSheet, SparringTurnReview } from '@/types/sparring';

export interface UseSparringReviewOptions {
  gameId: number | null;
  /** Saves the request for the games that cannot be Sparring games. */
  isBotGame: boolean;
  nodes: Map<NodeId, MoveNode>;
  mainLine: NodeId[];
  /** The 0-based index of the game move that led to the board's position, -1 off the main line. */
  mainlinePly: number;
  goToNode: (id: NodeId) => void;
  /** The strip has something better to show for this position than a turn nobody clicked. */
  isStripTaken: boolean;
  /** The turn to open with its breakdown (D-75): moves played before it, or null. */
  initialTurnPly: number | null;
}

/** A turn's points on the move list. */
export interface SparringMoveChip {
  /** Moves played before the turn. */
  ply: number;
  points: SparringPoints;
  /** The strip shows this turn because of the board, not the mouse. */
  isSelected: boolean;
}

/** The "Disagree?" button of the turn in the strip. */
export interface SparringTurnReport {
  ply: number;
  /** The full-move number, as the move list counts. */
  moveNumber: number;
  reasons: readonly DisagreeReason[];
  /** What the player sent before. */
  report: DisagreeReportData | null;
  onSubmit: (report: DisagreeReportData) => Promise<void>;
}

export interface SparringReview {
  /** The game's statistics; null when it is no finished Sparring game of the player. */
  score: SparringScoreSheet | null;
  /** Some turns are still being graded, right after the game. */
  isPending: boolean;
  /** The threats the answer on this position was graded by, or null without a graded question. */
  threats: PositionThreats | null;
  /** The player's arrow on this position when it was no threat, as UCI (D-74). */
  wrongArrow: string | null;
  chips: ReadonlyMap<NodeId, SparringMoveChip>;
  onChipClick: (ply: number) => void;
  /** The chip under the mouse; null when it left. */
  onChipHover: (ply: number | null) => void;
  /** What the strip shows instead of the move info; null: the usual strip. */
  breakdown: TurnBreakdown | null;
  /** The breakdown is only a look at a chip under the mouse, not the turn on the board. */
  isPreview: boolean;
  /** null: the turn in the strip lost no points, or is only a look at a chip under the mouse. */
  turnReport: SparringTurnReport | null;
}

/** The clicked turn: its breakdown stays in the strip, whatever else there is, until the board leaves its position (D-72). */
interface SelectedTurn {
  ply: number;
  /** False while a freshly opened game is still on its way to the position. */
  arrived: boolean;
}

const reviewKey = (gameId: number | null) => ['sparring', 'review', gameId] as const;

function selectedTurn(ply: number | null): SelectedTurn | null {
  return ply === null ? null : { ply, arrived: false };
}

export function useSparringReview({
  gameId,
  isBotGame,
  nodes,
  mainLine,
  mainlinePly,
  goToNode,
  isStripTaken,
  initialTurnPly,
}: UseSparringReviewOptions): SparringReview {
  const { data } = useQuery({
    queryKey: reviewKey(gameId),
    // Only runs with an id (`enabled`).
    queryFn: () => sparringApi.getReview(gameId!),
    enabled: gameId !== null && isBotGame,
    // "Review game" can come before the last answers are graded.
    refetchInterval: refetchWhilePending,
  });
  const queryClient = useQueryClient();
  const { mutateAsync: sendReport } = useMutation({
    // The game comes with the report: an open form outlives a change of the game on the board (browser
    // Back), and its report then went to the other game (Phase 292 review).
    mutationFn: ({ reportedGameId, ply, report }: { reportedGameId: number; ply: number; report: DisagreeReportData }) =>
      sparringApi.reportTurn(reportedGameId, ply, report),
    onSuccess: async (report, { reportedGameId, ply }) => {
      // Bug fix (Phase 292 review): a refetch that the server answered before the report would take the
      // "reported" state away again.
      await queryClient.cancelQueries({ queryKey: reviewKey(reportedGameId) });
      queryClient.setQueryData<SparringReviewResponse>(
        reviewKey(reportedGameId),
        (old) => old && { ...old, turns: old.turns.map((turn) => (turn.ply === ply ? { ...turn, report } : turn)) },
      );
    },
  });
  const byPly = useMemo(() => new Map<number, SparringTurnReview>(data?.turns.map((turn) => [turn.ply, turn])), [data]);

  const [selected, setSelected] = useState<SelectedTurn | null>(() => selectedTurn(initialTurnPly));
  const [hoveredPly, setHoveredPly] = useState<number | null>(null);
  // The server counts the moves played before the position.
  const boardPly = mainlinePly < 0 ? null : mainlinePly + 1;
  const isOnSelected = selected !== null && selected.ply === boardPly;
  // During render, not in an effect: the strip must not show the old turn for a frame.
  if (selected !== null && selected.arrived !== isOnSelected) {
    setSelected(isOnSelected ? { ...selected, arrived: true } : null);
  }
  // Every move of the board ends the hovering. Bug fix (review): the mouse still rests on a clicked
  // chip, and stepping on with the arrow keys kept the turn's text in place of Best and Punish.
  const [hoverBoardPly, setHoverBoardPly] = useState(boardPly);
  if (hoverBoardPly !== boardPly) {
    setHoverBoardPly(boardPly);
    setHoveredPly(null);
  }

  const onChipClick = useCallback(
    (ply: number): void => {
      const target = mainLine[ply - 1];
      if (target === undefined) return;
      trackFeature('board-tool', { target: 'sparring-turn' });
      setSelected(selectedTurn(ply));
      goToNode(target);
    },
    [mainLine, goToNode],
  );

  const turnOnBoard = boardPly === null ? undefined : byPly.get(boardPly);
  const isTurnShown = turnOnBoard !== undefined && turnOnBoard.points.possible > 0 && (isOnSelected || !isStripTaken);
  const selectedPly = isTurnShown ? turnOnBoard.ply : null;
  const chips = useMemo(() => {
    const found = new Map<NodeId, SparringMoveChip>();
    for (const { ply, points } of byPly.values()) {
      // A game can end between the answer and the move: then the chip is on the bot's last move.
      const nodeId = mainLine[ply] ?? mainLine[ply - 1];
      if (nodeId === undefined || points.possible === 0) continue;
      found.set(nodeId, { ply, points, isSelected: ply === selectedPly });
    }
    return found;
  }, [byPly, mainLine, selectedPly]);

  const shownPly = hoveredPly ?? selectedPly;
  const breakdown = useMemo((): TurnBreakdown | null => {
    const turn = shownPly === null ? undefined : byPly.get(shownPly);
    if (turn === undefined || turn.points.possible === 0) return null;
    const played = mainLine[turn.ply];
    const san = played === undefined ? undefined : nodes.get(played)?.san;
    return {
      moveText: san === undefined ? null : `${moveLabel(turn.ply, 0)} ${san}`,
      parts: reviewParts(turn),
    };
  }, [shownPly, byPly, mainLine, nodes]);

  const isHoveringAnother = hoveredPly !== null && hoveredPly !== selectedPly;
  const canReport = gameId !== null && isTurnShown && !isHoveringAnother && turnOnBoard.report_reasons.length > 0;

  const isThreatGraded = turnOnBoard !== undefined && (turnOnBoard.threat !== null || turnOnBoard.threats.length > 0);
  return {
    score: data?.score ?? null,
    isPending: (data?.pending ?? 0) > 0,
    threats: isThreatGraded ? turnOnBoard : null,
    wrongArrow: turnOnBoard?.wrong_arrow ?? null,
    chips,
    onChipClick,
    onChipHover: setHoveredPly,
    breakdown,
    isPreview: breakdown !== null && selectedPly === null,
    turnReport: canReport
      ? {
          ply: turnOnBoard.ply,
          moveNumber: Math.floor(turnOnBoard.ply / 2) + 1,
          reasons: turnOnBoard.report_reasons,
          report: turnOnBoard.report,
          onSubmit: async (report) => {
            await sendReport({ reportedGameId: gameId, ply: turnOnBoard.ply, report });
          },
        }
      : null,
  };
}
