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
 * Its steps are the reached questions and, when the last one was answered, Reply (Phase 282 D-34):
 * the better move played after it, with the trainer's move, the best one and the game's as chips, as
 * on Blunder Check's solution, and the game-move line. In one row with the threat the last question
 * would have had five chips. The steps and their move trees live in `useThreatSolutionSteps`.
 *
 * Prop-driven (D-24): it shows a solution it is given and reports Next; the only state it holds is
 * which step and which tree are on screen. Every reached question can be reviewed. At the
 * question position the board draws one arrow per chip, the lit chip's opaque and the others
 * translucent, as the reveal does. Phase 282 D-29: an arrow's colour says what the move is, not
 * its grade (the score chip and the move chip's mark carry that): every threat red, a smaller one
 * thin, a drawn arrow that is no threat neutral, the game move thin and white. The moves named as
 * "Also a threat" are red arrows without a chip, so they are always translucent (D-66), like a
 * red herring's alternatives on the puzzle reveal; the smaller threats are thin red arrows that
 * light with the threat chip. "You played" wording appears only for the trainer's own game
 * (AC-12).
 *
 * The report button belongs to a question's key, so Reply has none.
 *
 * The game line (D-37) is Blunder Check's, in the same places: under the board in the side layout,
 * in the side column where the board needs the height, under the move list when stacked.
 *
 * Analyze opens the game on /analysis at the question on screen (D-40), in the same tab as the
 * other Train modes: it hands the host what is on screen (`onAnalyze`), and the browser's Back
 * opens the solution there again (`restoredView`, Phase 282 D-31).
 */

import { useEffect, useCallback, useMemo, useRef } from 'react';
import type { ReactElement, ReactNode } from 'react';
import { EvalBar } from '@/components/analysis/EvalBar';
import { ChessBoard } from '@/components/board/ChessBoard';
import { BlunderCheckGameFooter } from '@/components/train/blunder-check/BlunderCheckGameFooter';
import {
  BLUNDER_CHECK_SIDE_CLASS,
  BLUNDER_CHECK_SIDE_FOOTER_CLASS,
  BlunderCheckStage,
} from '@/components/train/blunder-check/BlunderCheckStage';
import { GameMoveLine, VerdictExtras } from '@/components/train/GameMoveLine';
import { DisagreeReport } from '@/components/train/DisagreeReport';
import { TrainLineChips } from '@/components/train/TrainLineChips';
import { TrainMoveTreeList } from '@/components/train/TrainMoveTreeList';
import { TrainRevealControlsRow, TrainRevealFooter } from '@/components/train/TrainRevealActionBar';
import { TrainScoreChip } from '@/components/train/TrainVerdictDetails';
import { TrainVerdictCard, TrainVerdictStrip } from '@/components/train/TrainVerdictStrip';
import { blunderCheckPointsColors } from '@/components/train/trainPointsColors';
import { useIsTrainBandBar, useIsTrainShortSide, useIsTrainSideLayout } from '@/hooks/useIsDesktop';
import { useThreatSolutionSteps } from '@/hooks/useThreatSolutionSteps';
import type { TrainGradingEngine } from '@/hooks/useTrainGradingEngine';
import type { TrainRevealTree } from '@/hooks/useTrainRevealTree';
import { trackFeature } from '@/lib/analytics';
import { buildTrainPuzzleAnalysisUrl } from '@/lib/analysisUrl';
import type { DrillProgress } from '@/lib/blunderCheckDrill';
import { lineModelOverlay } from '@/lib/blunderCheckSolution';
import type { SolutionLineModel } from '@/lib/blunderCheckSolution';
import { THREAT_CHECK_REASONS } from '@/lib/disagreeReasons';
import { useEngineDisplaySettings } from '@/lib/engineSettings';
import { terminalPositionEval } from '@/lib/liveFlaw';
import { usePublishMobileBoardControls } from '@/lib/mobileBoardControls';
import type { Persona } from '@/lib/personas/personaRegistry';
import { uciToSquares } from '@/lib/sanToSquares';
import { STOCKFISH_ACCENT } from '@/lib/theme';
import type { ThreatSolutionView } from '@/lib/threatCheckSolutionMarker';
import { outcomeHeadline, resultTone } from '@/lib/threatCheckDrill';
import type { ResultTone } from '@/lib/threatCheckDrill';
import {
  alsoThreatUcis,
  betterMoveCopy,
  gameMoveCopy,
  litUcis,
  questionExplanation,
  refutationFor,
  smallerThreatUcis,
  solutionOverlay,
} from '@/lib/threatCheckSolution';
import type { BetterMoveCopy, GameMoveCopy, SolutionLine } from '@/lib/threatCheckSolution';
import { buildChipFocusOverlay, buildTrainFreePlayOverlay } from '@/lib/trainArrows';
import { resolveOffRootOverlay } from '@/lib/trainRevealBoardOverlay';
import type { RevealBoardOverlay } from '@/lib/trainRevealBoardOverlay';
import type { ChipGroup, RoleKey } from '@/lib/trainRevealLines';
import { cn } from '@/lib/utils';
import type { BetterMoveTier } from '@/types/blunderCheck';
import type { ThreatQuestionReport, ThreatSolutionQuestion, ThreatWindowSolution } from '@/types/threatCheck';

export interface ThreatCheckSolutionProps {
  solution: ThreatWindowSolution;
  /** The bot that hosted the window's drill gives its solution too. */
  persona: Persona;
  progress: DrillProgress;
  /** The session's grading engine: only its line search is used here, for Reply's lines. */
  engine: Pick<TrainGradingEngine, 'startGameMoveSearch'>;
  /** Advances to the next window (or the results). */
  onNext: () => void;
  /** Analyze was clicked: what is on screen, for the way back (D-31). */
  onAnalyze: (view: ThreatSolutionView) => void;
  /** What to open on after Back from Analyze; null opens on the last step. */
  restoredView: ThreatSolutionView | null;
  /**
   * Phase 282 D-08: sends the trainer's disagreement with one question's key. Without it the
   * solution shows no report button.
   */
  onReport?: (questionIdx: number, report: ThreatQuestionReport) => Promise<void>;
}

// A question chip's mark by its grade (D-70: a smaller threat is partial).
const TONE_MARK: Record<ResultTone, string> = { correct: '✓', partial: '~', wrong: '✗' };

// Reply's mark by the better move's grade. An inaccuracy scores the points too, but is no full hit.
const TIER_MARK: Record<BetterMoveTier, string> = {
  good: TONE_MARK.correct,
  inaccuracy: TONE_MARK.partial,
  wrong: TONE_MARK.wrong,
};

interface StepChip {
  /** Its test id suffix: the question's number, or `reply`. */
  id: string;
  label: string;
}

/** The steps in order, each with its mark; Reply has none when no move was played (D-34). */
function stepChips(solution: ThreatWindowSolution): StepChip[] {
  const chips = solution.questions.map((q) => ({
    id: `${q.question_idx}`,
    label: `${TONE_MARK[resultTone(q.result)]} M${q.question_idx}`,
  }));
  if (solution.better_move === null) return chips;
  const { tier } = solution.better_move;
  return [...chips, { id: 'reply', label: tier === null ? 'Reply' : `${TIER_MARK[tier]} Reply` }];
}

/**
 * The compact step selector: one small chip per reached question, marked right or wrong, then Reply.
 * User-facing wording (UAT round 2): a "sequence" is the stretch of the game, as in Blunder Check,
 * and its questions are counted as moves (M1, M2), one per opponent move. The code keeps
 * "window" and "question", as Blunder Check's code keeps "window".
 */
function StepChips({
  steps,
  active,
  onSelect,
  action,
}: {
  steps: StepChip[];
  active: number;
  onSelect: (position: number) => void;
  /** Right of the last chip, always on its line. null keeps the room, so that no chip moves; undefined: none. */
  action?: ReactNode;
}): ReactElement {
  const chips = steps.map((step, i) => (
    <button
      key={step.id}
      type="button"
      onClick={() => onSelect(i)}
      // The line chips' selection look (TrainLineChips), one size down.
      className={cn(
        'cursor-pointer rounded-md border px-2 py-0.5 text-sm font-semibold transition-all hover:-translate-y-px',
        i === active
          ? 'border-brand-brown bg-brand-brown/25 ring-2 ring-inset ring-brand-brown hover:bg-brand-brown/30'
          : 'border-border bg-card hover:bg-accent',
      )}
      data-testid={`threat-check-solution-move-chip-${step.id}`}
      aria-pressed={i === active}
    >
      {step.label}
    </button>
  ));
  return (
    <div role="group" aria-label="Moves" className="flex flex-wrap gap-1.5" data-testid="threat-check-solution-move-chips">
      {action === undefined ? (
        chips
      ) : (
        <>
          {chips.slice(0, -1)}
          <div className="flex min-h-7 grow items-center gap-1.5">
            {chips.at(-1)}
            {/* A container, so that the button shows its label only where the line has room for it. */}
            <div className="@container flex min-w-11 flex-1 justify-end">{action}</div>
          </div>
        </>
      )}
    </div>
  );
}

interface VerdictProps {
  solution: ThreatWindowSolution;
  question: ThreatSolutionQuestion;
  /** The better move's result, on Reply only (D-34); it replaces the question's grade. */
  betterMove: BetterMoveCopy | null;
  /** The game blunder's line, on Reply (or the last question of a window without it). */
  gameMove: GameMoveCopy | null;
  avatar?: ReactNode;
  /** False in the strip, whose own line already shows the heading. */
  showHeading?: boolean;
}

/** The verdict body: the window's outcome, the selected step's grade and the game blunder. */
function SolutionVerdict({
  solution,
  question,
  betterMove,
  gameMove,
  avatar,
  showHeading = true,
}: VerdictProps): ReactElement {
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
        {betterMove === null ? (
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
        ) : (
          <p data-testid="threat-check-solution-better-move">
            {betterMove.before}{' '}
            <TrainScoreChip points={betterMove.points} testid="threat-check-solution-better-move-points" />
            {betterMove.after}
          </p>
        )}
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

/** The threats drawn without a chip: the other accepted moves and the smaller threats. */
interface ChiplessThreats {
  also: readonly string[];
  smaller: readonly string[];
}

/**
 * What the board draws on top of the position. At the question position: one arrow per chip of
 * both trees, the lit chip's opaque, the other accepted moves translucent and the smaller threats
 * thin, as opaque as the threat (D-29). On Reply: its own chips' moves with their badges, and no
 * threats (D-34), as on Blunder Check's solution. Below it: the reveal's stepped-line board, i.e. the engine
 * arrows and the grade of a move the user played.
 */
function boardOverlay(
  question: ThreatSolutionQuestion,
  { lines, chips, reply }: { lines: readonly SolutionLine[]; chips: readonly ChipGroup[]; reply: SolutionLineModel | null },
  threats: ChiplessThreats,
  tree: TrainRevealTree,
  offLineOverlay: Parameters<typeof resolveOffRootOverlay>[0],
  engineArrowCount: number,
): RevealBoardOverlay {
  if (!tree.isAtRoot) return resolveOffRootOverlay(offLineOverlay, tree.pvLines, engineArrowCount, tree, chips);
  const replyLit = chips.find((chip) => chip.key === tree.activeChip);
  const overlay =
    reply === null
      ? buildChipFocusOverlay(
          solutionOverlay(lines, threats.also, threats.smaller),
          litUcis(lines, tree.activeChip, threats.smaller),
        )
      : buildChipFocusOverlay(lineModelOverlay(reply), replyLit === undefined ? null : [replyLit.uci]);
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
  engine,
  onNext,
  onAnalyze,
  restoredView,
  onReport,
}: ThreatCheckSolutionProps): ReactElement {
  const boardRef = useRef<HTMLDivElement>(null);
  const isSideLayout = useIsTrainSideLayout();
  const isShortSide = useIsTrainShortSide();
  const isBandBar = useIsTrainBandBar();
  // Exactly one bar, as in Blunder Check: the side column's controls row and footer, or the
  // fixed bottom bar (stacked layout and landscape band).
  const actionsInSide = isSideLayout && !isBandBar;

  const steps = useThreatSolutionSteps(solution, restoredView, engine, boardRef);
  const { question, reply, chips, tree } = steps;
  const onReply = reply !== null;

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
  const latest = useRef({ snapshot: steps.snapshot, onAnalyze });
  useEffect(() => {
    latest.current = { snapshot: steps.snapshot, onAnalyze };
  });
  // Stable: the bottom bar publishes it.
  const handleAnalyzeClick = useCallback((): void => {
    trackFeature('action', { target: 'threat-check-analyze' });
    const view = latest.current.snapshot();
    if (view !== null) latest.current.onAnalyze(view);
  }, []);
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
          },
    [actionsInSide, goBack, goForward, goToRoot, canGoBack, canGoForward, onNext, analyzeTo, handleAnalyzeClick],
  );
  usePublishMobileBoardControls(mobileControls);

  if (question === undefined) {
    return <p className="text-sm text-muted-foreground">No move was reached.</p>;
  }

  const selectLine = (key: RoleKey): void => {
    trackFeature('action', { target: 'threat-check-line' });
    steps.selectChip(key);
  };

  const overlay = boardOverlay(
    question,
    steps,
    { also: alsoThreatUcis(question, refutationFor(solution, question)), smaller: smallerThreatUcis(question) },
    tree,
    offLineOverlay,
    sfArrows,
  );
  // The game's blunder is named on Reply; a window without Reply keeps it on its last question.
  const isLastStep = onReply || (solution.better_move === null && question === solution.questions.at(-1));
  const gameMove = isLastStep ? gameMoveCopy(solution, question) : null;
  const betterMove = onReply ? betterMoveCopy(solution, question) : null;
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
  const gameFooter = (
    <BlunderCheckGameFooter
      gameId={solution.game_id}
      isOwn={solution.is_own}
      gameInfo={solution.game_info}
      testIdPrefix="threat-check"
    />
  );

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
          onPieceDrop={steps.playMove}
          maxWidth={maxWidth}
          resize={resize}
        />
      )}
      underBoard={gameFooter}
      side={
        <div className={BLUNDER_CHECK_SIDE_CLASS} data-testid="threat-check-solution-panel">
          {isSideLayout ? (
            <TrainVerdictCard
              persona={persona}
              renderDetails={(avatar) => (
                <SolutionVerdict
                  solution={solution}
                  question={question}
                  betterMove={betterMove}
                  gameMove={gameMove}
                  avatar={avatar}
                />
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
              <SolutionVerdict
                solution={solution}
                question={question}
                betterMove={betterMove}
                gameMove={gameMove}
                showHeading={false}
              />
            </TrainVerdictStrip>
          )}
          {/* The report button sits with the move chips: it is about the move that is selected. */}
          <StepChips
            steps={stepChips(solution)}
            active={steps.position}
            onSelect={steps.selectStep}
            action={
              onReport &&
              (onReply ? null : (
                <DisagreeReport
                  key={question.question_idx}
                  title={`Disagree with move ${question.question_idx}?`}
                  reasons={THREAT_CHECK_REASONS}
                  report={question.report}
                  onSubmit={(report) => onReport(question.question_idx, report)}
                />
              ))
            }
          />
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
              />
            )}
            <TrainMoveTreeList tree={tree} flipped={flipped} />
          </div>
          {/* Exactly where the stage does not render `underBoard` (its gate), as in Blunder Check. */}
          {(!isSideLayout || isShortSide || isBandBar) && gameFooter}
          {actionsInSide && <TrainRevealFooter onNext={onNext} className={BLUNDER_CHECK_SIDE_FOOTER_CLASS} />}
        </div>
      }
    />
  );
}
