/**
 * useThreatSolutionSteps: which step of a Threat Check solution is on screen, and the move trees
 * behind it (Phase 273 D-59, Phase 282 D-31 and D-34).
 *
 * The steps are the reached questions and, when the last question was answered, Reply: the better
 * move that followed it. Reply starts in the last question's position, but it asks for the
 * player's move and not for the opponent's, so it has a tree and chips of its own.
 *
 * A question has two start positions, so it has two trees: `pass` starts after the player's pass
 * (the opponent to move again: the threat, a wrong arrow) and `game` in the question itself (the
 * player's best move, their own tries, the game's continuation of a window without Reply). One is
 * on screen; the other rests at its start. Both starts look the same on the board, so at the start
 * a piece of either colour can be moved: the drop goes to the tree whose side it is.
 *
 * Only the tree on screen is active, runs its engine and takes the arrow keys. Leaving a step
 * empties its trees, so coming back to it starts afresh.
 */

import { useMemo, useState } from 'react';
import type { RefObject } from 'react';
import { Chess, DEFAULT_POSITION } from 'chess.js';
import { useSolutionLines } from '@/hooks/useSolutionLines';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import { useTrainRevealTree } from '@/hooks/useTrainRevealTree';
import type { TrainRevealTree } from '@/hooks/useTrainRevealTree';
import { lineModelChips, lineModelUcis } from '@/lib/blunderCheckSolution';
import type { SolutionLineModel } from '@/lib/blunderCheckSolution';
import { nullMoveFen } from '@/lib/threatCheckDrill';
import { defaultLineKey, replyFocus, replyLineModel, solutionLines } from '@/lib/threatCheckSolution';
import type { SolutionLine } from '@/lib/threatCheckSolution';
import type { ThreatSolutionSide, ThreatSolutionView } from '@/lib/threatCheckSolutionMarker';
import type { ChipGroup, RoleKey } from '@/lib/trainRevealLines';
import type { ThreatSolutionQuestion, ThreatWindowSolution } from '@/types/threatCheck';

const NO_UCIS: readonly string[] = [];

/** The tree that moves the piece on `square`: the player's pieces move in the question itself. */
function sideOfPiece(fen: string, square: string): ThreatSolutionSide | null {
  try {
    const board = new Chess(fen);
    // chess.js types `get` by its Square union; an unknown square reads as empty.
    const piece = board.get(square as Parameters<typeof board.get>[0]);
    if (!piece) return null;
    return piece.color === board.turn() ? 'game' : 'pass';
  } catch {
    return null;
  }
}

/** The position of Reply is one past the last question's. */
function restoredPosition(solution: ThreatWindowSolution, view: ThreatSolutionView | null): number | null {
  if (view === null) return null;
  const { questions } = solution;
  if (view.step === 'reply') return solution.better_move === null ? null : questions.length;
  const position = questions.findIndex((q) => q.question_idx === view.questionIdx);
  return position >= 0 ? position : null;
}

/**
 * Reply when the sequence has it (D-34), else its last question (a sequence a closing session
 * ended, or one that ended on a wrong answer before Phase 283). Owner decision 2026-12-20 (Phase
 * 283 D-18): a sequence played through opens on its last position too, mistakes or not. The
 * chips mark each wrong answer, and the trainer steps back to them on their own.
 */
function openingPosition(solution: ThreatWindowSolution): number {
  const { length } = solution.questions;
  return solution.better_move === null ? Math.max(0, length - 1) : length;
}

export interface ThreatSolutionSteps {
  /** The step on screen: a question's position, or `questions.length` for Reply. */
  position: number;
  selectStep: (position: number) => void;
  /** The question on screen; on Reply the last one, whose position it shares. */
  question: ThreatSolutionQuestion | undefined;
  /** Reply's moves while Reply is on screen, else null. */
  reply: SolutionLineModel | null;
  /** The question's lines; empty on Reply. */
  lines: SolutionLine[];
  chips: ChipGroup[];
  tree: TrainRevealTree;
  selectChip: (key: RoleKey) => void;
  /** A drop on the board: forks a sideline in place. False refuses it. */
  playMove: (from: string, to: string) => boolean;
  /** What is on screen, for the way back from Analyze. Read it from an event handler. */
  snapshot: () => ThreatSolutionView | null;
}

export function useThreatSolutionSteps(
  solution: ThreatWindowSolution,
  restoredView: ThreatSolutionView | null,
  engine: Pick<TrainGradingEngine, 'startGameMoveSearch'>,
  boardRef: RefObject<HTMLDivElement | null>,
): ThreatSolutionSteps {
  const { questions } = solution;
  const restoredAt = restoredPosition(solution, restoredView);
  const [position, setPosition] = useState(restoredAt ?? openingPosition(solution));
  // The restored moves, until another step is picked: coming back to this one then starts
  // afresh, as it does without a restore.
  const [restored, setRestored] = useState(restoredAt === null ? null : restoredView);
  const restoredTrees = restored?.step === 'question' ? restored.trees : null;
  // The tree on screen, keyed to its question so another question falls back to its default.
  const [sideChoice, setSideChoice] = useState<{ position: number; side: ThreatSolutionSide } | null>(
    restoredAt !== null && restoredView?.step === 'question' ? { position: restoredAt, side: restoredView.side } : null,
  );

  const onReply = position === questions.length && solution.better_move !== null;
  const questionPos = Math.min(position, questions.length - 1);
  const question = questions[questionPos] ?? questions[0];
  const onQuestion = question !== undefined && !onReply;
  const questionFen = question?.fen ?? DEFAULT_POSITION;
  const passFen = useMemo(() => nullMoveFen(questionFen), [questionFen]);

  const isLast = questionPos === questions.length - 1;
  const lines = useMemo(
    () => (question === undefined || onReply ? [] : solutionLines(solution, question, isLast)),
    [solution, question, onReply, isLast],
  );
  const passChips = useMemo(() => lines.filter((line) => line.side === 'pass').map((line) => line.chip), [lines]);
  const gameChips = useMemo(() => lines.filter((line) => line.side === 'game').map((line) => line.chip), [lines]);
  // Opens on the threat (or the wrong arrow); a question without either opens in itself.
  const defaultSide: ThreatSolutionSide = passChips.length > 0 ? 'pass' : 'game';
  const side = sideChoice?.position === position ? sideChoice.side : defaultSide;

  // Reply's lines are browser-engine searches, as on Blunder Check's solution. They start with the
  // screen, whichever step is on it: Reply is the step it opens on.
  const lastQuestion = questions.at(-1);
  const model = useMemo(
    () => (lastQuestion === undefined ? null : replyLineModel(solution, lastQuestion)),
    [solution, lastQuestion],
  );
  const replyFen = lastQuestion?.fen ?? DEFAULT_POSITION;
  // By value: a report sent from a question hands in a new solution object with the same moves, and
  // a new array would search all of Reply's lines again (review fix, Phase 282).
  const replyUcisKey = model === null ? '' : lineModelUcis(model).join(' ');
  const replyUcis = useMemo(() => (replyUcisKey === '' ? NO_UCIS : replyUcisKey.split(' ')), [replyUcisKey]);
  const { lines: searched, settled } = useSolutionLines(replyFen, replyUcis, engine.startGameMoveSearch);
  const replyChips = useMemo(
    () => (model === null ? [] : lineModelChips(model, searched)),
    [model, searched],
  );

  const passTree = useTrainRevealTree({
    startFen: passFen,
    active: onQuestion,
    chips: passChips,
    // Reply's line searches first, whichever step is on screen: the two engines never compete.
    engineEnabled: settled && side === 'pass',
    navContainerRef: side === 'pass' ? boardRef : null,
    defaultFocus: defaultLineKey(lines.filter((line) => line.side === 'pass')) ?? 'threat',
    restored: restoredTrees?.pass ?? null,
  });
  const gameTree = useTrainRevealTree({
    startFen: questionFen,
    active: onQuestion,
    chips: gameChips,
    engineEnabled: settled && side === 'game',
    navContainerRef: side === 'game' ? boardRef : null,
    defaultFocus: gameChips[0]?.key ?? 'game',
    restored: restoredTrees?.game ?? null,
  });
  const replyTree = useTrainRevealTree({
    startFen: replyFen,
    active: onReply,
    chips: replyChips,
    engineEnabled: settled,
    navContainerRef: onReply ? boardRef : null,
    defaultFocus: model === null ? 'your' : replyFocus(model),
    restored: restored?.step === 'reply' ? restored.tree : null,
  });
  // Bug fix (Phase 282 review): the last question has no chip for the player's side since Reply took
  // the Game chip, so an own move that was taken back left every arrow dimmed. Back at its start,
  // a side without chips hands the board back to the default one. (State adjusted while rendering,
  // on the change only: a restored own move is not on the board yet in the first render.)
  const [gameMoved, setGameMoved] = useState(false);
  if (gameMoved === gameTree.isAtRoot) {
    setGameMoved(!gameTree.isAtRoot);
    if (gameTree.isAtRoot && side === 'game' && gameChips.length === 0) setSideChoice(null);
  }
  const questionTree = side === 'pass' ? passTree : gameTree;
  const tree = onReply ? replyTree : questionTree;

  const selectStep = (next: number): void => {
    if (next === position) return;
    setRestored(null);
    setSideChoice(null);
    setPosition(next);
  };
  const treeOf = (which: ThreatSolutionSide): TrainRevealTree => (which === 'pass' ? passTree : gameTree);
  const selectChip = (key: RoleKey): void => {
    const target = lines.find((line) => line.chip.key === key)?.side;
    if (onReply || target === undefined) {
      tree.selectChip(key);
      return;
    }
    if (target !== side) {
      // The tree that leaves the screen rests at its start, so it is entered there next time.
      tree.goToRoot();
      setSideChoice({ position, side: target });
    }
    treeOf(target).selectChip(key);
  };
  const playMove = (from: string, to: string): boolean => {
    if (onReply) return replyTree.playMove(from, to);
    const target = tree.isAtRoot ? (sideOfPiece(questionFen, from) ?? side) : side;
    if (!treeOf(target).playMove(from, to)) return false;
    if (target !== side) setSideChoice({ position, side: target });
    return true;
  };
  const snapshot = (): ThreatSolutionView | null => {
    if (onReply) return { step: 'reply', tree: replyTree.snapshot() };
    if (question === undefined) return null;
    return {
      step: 'question',
      questionIdx: question.question_idx,
      side,
      trees: { pass: passTree.snapshot(), game: gameTree.snapshot() },
    };
  };

  return {
    position,
    selectStep,
    question,
    reply: onReply ? model : null,
    lines,
    chips: onReply ? replyChips : lines.map((line) => line.chip),
    tree,
    selectChip,
    playMove,
    snapshot,
  };
}
