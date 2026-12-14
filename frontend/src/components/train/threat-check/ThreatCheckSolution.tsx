/**
 * ThreatCheckSolution: the solution of one ended Threat Check window (Phase 273, D-10, D-17, D-24,
 * D-40 to D-43, D-46).
 *
 * Built from Blunder Check's solution parts (D-46, UAT): the host's verdict card (a strip in the
 * stacked layout), the line chips (`TrainLineChips`), the reveal's stepping controls with Analyze
 * and Next (in the side column on desktop, in the fixed bottom bar otherwise) and the reveal's
 * move list (`TrainMoveTreeList`).
 *
 * The board follows the reveal move tree (`useTrainRevealTree`), as in Blunder Check (D-59, UAT
 * round 5, replaces D-53's line stepper): a chip owns its first move, the rest of its line is the
 * dimmed preview (the server's line first, the live engine line once it is deep enough), the
 * Stockfish row follows the board and a move played on the board forks a sideline.
 *
 * A question has two start positions, so it has two trees: the `pass` tree starts after the
 * player's pass (the opponent to move again: the threat, a wrong arrow) and the `game` tree in the
 * question itself (the game's continuation, the player's own tries). One is on screen; the other
 * rests at its start. Both starts look the same on the board, so at the start a piece of either
 * colour can be moved: the drop goes to the tree whose side it is.
 *
 * Prop-driven (D-24): it shows a solution it is given and reports Next; the only state it holds is
 * which question and which tree are on screen. Every reached question can be reviewed. At the
 * question position the board draws one arrow per chip, the lit chip's opaque and the others
 * translucent, as the reveal does. Phase 282 D-29: an arrow's colour says what the move is, not
 * its grade (the score chip and the move chip's mark carry that): every threat red, a smaller one
 * thin, a drawn arrow that is no threat neutral, the game move thin and white. The moves named as
 * "Also a threat" are red arrows without a chip, so they are always translucent (D-66), like a
 * red herring's alternatives on the puzzle reveal; the smaller threats are thin red arrows that
 * light with the threat chip. "You played" wording appears only for the trainer's own game
 * (AC-12).
 *
 * Analyze opens the game on /analysis at the question on screen, in a new tab (D-40), so the
 * drill keeps its place.
 */

import { useCallback, useMemo, useRef, useState } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { Chess, DEFAULT_POSITION } from 'chess.js';
import { EvalBar } from '@/components/analysis/EvalBar';
import { ChessBoard } from '@/components/board/ChessBoard';
import {
  BLUNDER_CHECK_SIDE_CLASS,
  BLUNDER_CHECK_SIDE_FOOTER_CLASS,
  BlunderCheckStage,
} from '@/components/train/blunder-check/BlunderCheckStage';
import { GameMoveLine, VerdictExtras } from '@/components/train/GameMoveLine';
import { ThreatCheckReport } from '@/components/train/threat-check/ThreatCheckReport';
import { TrainLineChips } from '@/components/train/TrainLineChips';
import { TrainMoveTreeList } from '@/components/train/TrainMoveTreeList';
import { TrainRevealControlsRow, TrainRevealFooter } from '@/components/train/TrainRevealActionBar';
import { TrainScoreChip } from '@/components/train/TrainVerdictDetails';
import { TrainVerdictCard, TrainVerdictStrip } from '@/components/train/TrainVerdictStrip';
import { blunderCheckPointsColors } from '@/components/train/trainPointsColors';
import { useIsTrainBandBar, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { useTrainRevealTree } from '@/hooks/useTrainRevealTree';
import type { TrainRevealTree } from '@/hooks/useTrainRevealTree';
import { trackFeature } from '@/lib/analytics';
import { buildTrainPuzzleAnalysisUrl } from '@/lib/analysisUrl';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import { useEngineDisplaySettings } from '@/lib/engineSettings';
import { terminalPositionEval } from '@/lib/liveFlaw';
import { usePublishMobileBoardControls } from '@/lib/mobileBoardControls';
import type { Persona } from '@/lib/personas/personaRegistry';
import { uciToSquares } from '@/lib/sanToSquares';
import { STOCKFISH_ACCENT } from '@/lib/theme';
import { nullMoveFen, outcomeHeadline, resultTone } from '@/lib/threatCheckDrill';
import type { ResultTone } from '@/lib/threatCheckDrill';
import {
  alsoThreatUcis,
  defaultLineKey,
  gameMoveCopy,
  litUcis,
  questionExplanation,
  refutationFor,
  smallerThreatUcis,
  solutionLines,
  solutionOverlay,
} from '@/lib/threatCheckSolution';
import type { GameMoveCopy, SolutionLine } from '@/lib/threatCheckSolution';
import { buildChipFocusOverlay, buildTrainFreePlayOverlay } from '@/lib/trainArrows';
import { resolveOffRootOverlay } from '@/lib/trainRevealBoardOverlay';
import type { RevealBoardOverlay } from '@/lib/trainRevealBoardOverlay';
import type { RoleKey } from '@/lib/trainRevealLines';
import { cn } from '@/lib/utils';
import type { ThreatQuestionReport, ThreatSolutionQuestion, ThreatWindowSolution } from '@/types/threatCheck';

export interface ThreatCheckSolutionProps {
  solution: ThreatWindowSolution;
  /** The bot that hosted the window's drill gives its solution too. */
  persona: Persona;
  progress: DrillProgress;
  /** Advances to the next window (or the results). */
  onNext: () => void;
  /**
   * Phase 282 D-08: sends the trainer's disagreement with one question's key. Without it the
   * solution shows no report button.
   */
  onReport?: (questionIdx: number, report: ThreatQuestionReport) => Promise<void>;
}

// A question chip's mark by its grade (D-70: a smaller threat is partial).
const TONE_MARK: Record<ResultTone, string> = { correct: '✓', partial: '~', wrong: '✗' };

/**
 * The compact question selector: one small chip per reached question, marked right or wrong.
 * User-facing wording (UAT round 2): a "sequence" is the stretch of the game, as in Blunder Check,
 * and its questions are counted as moves (M1, M2), one per opponent move. The code keeps
 * "window" and "question", as Blunder Check's code keeps "window".
 */
function QuestionChips({
  questions,
  active,
  onSelect,
}: {
  questions: ThreatSolutionQuestion[];
  active: number;
  onSelect: (idx: number) => void;
}): ReactElement {
  return (
    <div role="group" aria-label="Moves" className="flex flex-wrap gap-1.5" data-testid="threat-check-solution-move-chips">
      {questions.map((q, i) => (
        <button
          key={q.question_idx}
          type="button"
          onClick={() => onSelect(i)}
          // The line chips' selection look (TrainLineChips), one size down.
          className={cn(
            'cursor-pointer rounded-md border px-2 py-0.5 text-sm font-semibold transition-all hover:-translate-y-px',
            i === active
              ? 'border-brand-brown bg-brand-brown/25 ring-2 ring-inset ring-brand-brown hover:bg-brand-brown/30'
              : 'border-border bg-card hover:bg-accent',
          )}
          data-testid={`threat-check-solution-move-chip-${q.question_idx}`}
          aria-pressed={i === active}
        >
          {TONE_MARK[resultTone(q.result)]} M{q.question_idx}
        </button>
      ))}
    </div>
  );
}

interface VerdictProps {
  solution: ThreatWindowSolution;
  question: ThreatSolutionQuestion;
  /** The game blunder's line, on the anchor question only. */
  gameMove: GameMoveCopy | null;
  avatar?: ReactNode;
  /** False in the strip, whose own line already shows the heading. */
  showHeading?: boolean;
}

/** The verdict body: the window's outcome, the selected question's grade and the game blunder. */
function SolutionVerdict({ solution, question, gameMove, avatar, showHeading = true }: VerdictProps): ReactElement {
  return (
    <div className="flex flex-col gap-2">
      {/* flow-root contains the floated avatar, so the divider block below keeps the full width. */}
      <div className="flow-root">
        {avatar}
        {showHeading && (
          <h2 className="font-semibold" data-testid="threat-check-solution-headline">
            {outcomeHeadline(solution.outcome, solution.questions.map((q) => q.result))}
          </h2>
        )}
        <p className="text-muted-foreground" data-testid="threat-check-solution-points">
          {solution.window_points} of {solution.points_possible} points
        </p>
        <p>
          <span data-testid="threat-check-solution-explanation">
            {questionExplanation(question, refutationFor(solution, question))}
          </span>{' '}
          {/* With its max, a smaller threat's +1 is the partial yellow, not the full green. */}
          <TrainScoreChip
            points={question.points_awarded}
            max={question.points_possible}
            testid="threat-check-solution-move-points"
          />
        </p>
      </div>
      {gameMove !== null && (
        <VerdictExtras testid="threat-check-solution-extras">
          {gameMove.parts.length > 0 ? (
            <GameMoveLine parts={gameMove.parts} head={gameMove.head} />
          ) : (
            <p data-testid="threat-check-solution-game-move">{gameMove.fallback}</p>
          )}
        </VerdictExtras>
      )}
    </div>
  );
}

/** Search depth handed to the eval bar for a finished game, so a mate fills the bar (Blunder Check's device). */
const TERMINAL_EVAL_DEPTH = 99;

/** Which of a question's two trees: after the player's pass, or the question itself. */
type TreeSide = 'pass' | 'game';

/** The tree a line chip lives in: the game's continuation starts in the question itself. */
function sideOfChip(key: RoleKey): TreeSide {
  return key === 'game' ? 'game' : 'pass';
}

/** The tree that moves the piece on `square`: the player's pieces move in the question itself. */
function sideOfPiece(fen: string, square: string): TreeSide | null {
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

/** The threats drawn without a chip: the other accepted moves and the smaller threats. */
interface ChiplessThreats {
  also: readonly string[];
  smaller: readonly string[];
}

/**
 * What the board draws on top of the position. At the question position: one arrow per chip of
 * both trees, the lit chip's opaque, the other accepted moves translucent and the smaller threats
 * thin, as opaque as the threat (D-29). Below it: the reveal's stepped-line board, i.e. the engine
 * arrows and the grade of a move the user played.
 */
function boardOverlay(
  question: ThreatSolutionQuestion,
  lines: readonly SolutionLine[],
  threats: ChiplessThreats,
  tree: TrainRevealTree,
  offLineOverlay: Parameters<typeof resolveOffRootOverlay>[0],
  engineArrowCount: number,
): RevealBoardOverlay {
  const chips = lines.map((entry) => entry.chip);
  if (!tree.isAtRoot) return resolveOffRootOverlay(offLineOverlay, tree.pvLines, engineArrowCount, tree, chips);
  const overlay = buildChipFocusOverlay(
    solutionOverlay(lines, threats.also, threats.smaller),
    litUcis(lines, tree.activeChip, threats.smaller),
  );
  return {
    arrows: overlay.arrows,
    markers: overlay.markers,
    lastMove: uciToSquares(question.last_move_uci),
    lastMoveColor: undefined,
  };
}

export function ThreatCheckSolution({
  solution,
  persona,
  progress,
  onNext,
  onReport,
}: ThreatCheckSolutionProps): ReactElement {
  // Opens on the question that ended the window (the last reached one).
  const [questionPos, setQuestionPos] = useState(Math.max(0, solution.questions.length - 1));
  // The tree on screen, keyed to its question so another question falls back to its default.
  const [sideChoice, setSideChoice] = useState<{ question: number; side: TreeSide } | null>(null);
  const boardRef = useRef<HTMLDivElement>(null);
  const isSideLayout = useIsTrainSideLayout();
  const isBandBar = useIsTrainBandBar();
  // Exactly one bar, as in Blunder Check: the side column's controls row and footer, or the
  // fixed bottom bar (stacked layout and landscape band).
  const actionsInSide = isSideLayout && !isBandBar;

  const question = solution.questions[questionPos] ?? solution.questions[0];
  const isLast = questionPos === solution.questions.length - 1;
  const questionFen = question?.fen ?? DEFAULT_POSITION;
  const passFen = useMemo(() => nullMoveFen(questionFen), [questionFen]);
  const lines = useMemo(
    () => (question === undefined ? [] : solutionLines(solution, question, isLast)),
    [solution, question, isLast],
  );
  const chips = useMemo(() => lines.map((entry) => entry.chip), [lines]);
  const passChips = useMemo(() => chips.filter((chip) => sideOfChip(chip.key) === 'pass'), [chips]);
  const gameChips = useMemo(() => chips.filter((chip) => sideOfChip(chip.key) === 'game'), [chips]);
  // Opens on the threat (or the wrong arrow); a question without either opens in itself.
  const defaultSide: TreeSide = passChips.length > 0 ? 'pass' : 'game';
  const side = sideChoice !== null && sideChoice.question === questionPos ? sideChoice.side : defaultSide;

  // Only the tree on screen runs its engine and takes the arrow keys.
  const passTree = useTrainRevealTree({
    startFen: passFen,
    active: question !== undefined,
    chips: passChips,
    engineEnabled: side === 'pass',
    navContainerRef: side === 'pass' ? boardRef : null,
    defaultFocus: defaultLineKey(lines.filter((entry) => sideOfChip(entry.chip.key) === 'pass')) ?? 'best',
  });
  const gameTree = useTrainRevealTree({
    startFen: questionFen,
    active: question !== undefined,
    chips: gameChips,
    engineEnabled: side === 'game',
    navContainerRef: side === 'game' ? boardRef : null,
    defaultFocus: 'game',
  });
  const tree = side === 'pass' ? passTree : gameTree;

  const { sfArrows } = useEngineDisplaySettings();
  const treePvLines = tree.pvLines;
  const treeFen = tree.fen;
  const offLineOverlay = useMemo(
    () => buildTrainFreePlayOverlay(treePvLines, sfArrows, treeFen),
    [treePvLines, sfArrows, treeFen],
  );

  const analyzeTo =
    solution.game_id === null || question === undefined
      ? null
      : buildTrainPuzzleAnalysisUrl(solution.game_id, question.ply);
  const handleAnalyzeClick = useCallback(() => trackFeature('action', { target: 'threat-check-analyze' }), []);
  const { goBack, goForward, goToRoot, canGoBack, canGoForward } = tree;
  const mobileControls = useMemo<Parameters<typeof usePublishMobileBoardControls>[0]>(
    () =>
      actionsInSide
        ? null
        : {
            onBack: goBack,
            onForward: goForward,
            onReset: goToRoot,
            canGoBack,
            canGoForward,
            canReset: canGoBack,
            onNext,
            analyzeTo,
            onAnalyzeClick: handleAnalyzeClick,
            analyzeNewTab: true,
          },
    [actionsInSide, goBack, goForward, goToRoot, canGoBack, canGoForward, onNext, analyzeTo, handleAnalyzeClick],
  );
  usePublishMobileBoardControls(mobileControls);

  if (question === undefined) {
    return <p className="text-sm text-muted-foreground">No move was reached.</p>;
  }

  const treeOf = (which: TreeSide): TrainRevealTree => (which === 'pass' ? passTree : gameTree);
  const showSide = (which: TreeSide): void => setSideChoice({ question: questionPos, side: which });
  const selectLine = (key: RoleKey): void => {
    trackFeature('action', { target: 'threat-check-line' });
    const target = sideOfChip(key);
    if (target !== side) {
      // The tree that leaves the screen rests at its start, so it is entered there next time.
      tree.goToRoot();
      showSide(target);
    }
    treeOf(target).selectChip(key);
  };
  // A drop forks a sideline in place. At the question position the two trees look alike, so the
  // piece's colour picks the tree: the opponent's moves after the pass, the player's in the question.
  const handlePieceDrop = (from: string, to: string): boolean => {
    const target = tree.isAtRoot ? (sideOfPiece(question.fen, from) ?? side) : side;
    if (!treeOf(target).playMove(from, to)) return false;
    if (target !== side) showSide(target);
    return true;
  };

  const overlay = boardOverlay(
    question,
    lines,
    { also: alsoThreatUcis(question, refutationFor(solution, question)), smaller: smallerThreatUcis(question) },
    tree,
    offLineOverlay,
    sfArrows,
  );
  const gameMove = isLast ? gameMoveCopy(solution, question) : null;
  const flipped = solution.orientation === 'black';
  // A finished game's result first (the rules know it), else the engine's reading of the tree on
  // screen. At the question position that is the tree's own start: after the pass while the
  // Threat or Arrow chip is lit, the question itself on the Game chip.
  const terminal = terminalPositionEval(tree.fen);
  const evalReading =
    terminal === null
      ? tree.evalReading
      : { evalCp: terminal.cp, evalMate: terminal.mate, depth: TERMINAL_EVAL_DEPTH };
  const heading = outcomeHeadline(solution.outcome, solution.questions.map((q) => q.result));

  return (
    <BlunderCheckStage
      progress={progress}
      testId="threat-check-solution"
      boardRef={boardRef}
      evalBar={
        <EvalBar
          evalCp={evalReading.evalCp}
          evalMate={evalReading.evalMate}
          depth={evalReading.depth}
          flipped={flipped}
          accentColor={STOCKFISH_ACCENT}
          testId="threat-check-eval-bar"
          className="h-full w-full"
        />
      }
      renderBoard={(maxWidth, resize) => (
        <ChessBoard
          id="chessboard"
          // The question as it was asked (the player to move), whichever tree is on screen.
          position={tree.isAtRoot ? question.fen : tree.fen}
          flipped={flipped}
          lastMove={overlay.lastMove}
          lastMoveColor={overlay.lastMoveColor}
          arrows={overlay.arrows}
          squareMarkers={overlay.markers}
          onPieceDrop={handlePieceDrop}
          maxWidth={maxWidth}
          resize={resize}
        />
      )}
      side={
        <div className={BLUNDER_CHECK_SIDE_CLASS} data-testid="threat-check-solution-panel">
          {isSideLayout ? (
            <TrainVerdictCard
              persona={persona}
              renderDetails={(avatar) => (
                <SolutionVerdict solution={solution} question={question} gameMove={gameMove} avatar={avatar} />
              )}
            />
          ) : (
            <TrainVerdictStrip
              persona={persona}
              points={solution.window_points}
              pointsColors={blunderCheckPointsColors(solution.window_points)}
              line={heading}
              panelTarget="threat-check-verdict-strip"
            >
              <SolutionVerdict solution={solution} question={question} gameMove={gameMove} showHeading={false} />
            </TrainVerdictStrip>
          )}
          {/* The report button sits with the move chips: it is about the move that is selected. */}
          <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
            <QuestionChips questions={solution.questions} active={questionPos} onSelect={setQuestionPos} />
            {onReport !== undefined && (
              <ThreatCheckReport
                key={question.question_idx}
                questionIdx={question.question_idx}
                report={question.report}
                onSubmit={(report) => onReport(question.question_idx, report)}
              />
            )}
          </div>
          <div className="flex flex-col gap-4" data-testid="threat-check-solution-lines">
            {chips.length > 0 && (
              <TrainLineChips chips={chips} activeChip={tree.activeChip} onSelect={selectLine} sanOnlyGameMove={null} />
            )}
            {actionsInSide && (
              <TrainRevealControlsRow
                onRewind={goToRoot}
                onBack={goBack}
                onForward={goForward}
                canRewind={canGoBack}
                canGoBack={canGoBack}
                canGoForward={canGoForward}
                analyzeTo={analyzeTo}
                onAnalyzeClick={handleAnalyzeClick}
                analyzeNewTab
              />
            )}
            <TrainMoveTreeList tree={tree} flipped={flipped} />
          </div>
          {actionsInSide && <TrainRevealFooter onNext={onNext} className={BLUNDER_CHECK_SIDE_FOOTER_CLASS} />}
        </div>
      }
    />
  );
}
