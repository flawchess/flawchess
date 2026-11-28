import type { Dispatch, ReactElement, ReactNode, SetStateAction } from 'react';
import { ArrowLeftRight, ChartNoAxesColumn, ChessKnight, ChevronDown, ClipboardPaste, Copy, Cpu, Link, Share2, User } from 'lucide-react';
import { toast } from 'sonner';
import { Card, CardHeader, CardBody } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from '@/components/ui/dropdown-menu';
import { InfoPopover } from '@/components/ui/info-popover';
import { cn } from '@/lib/utils';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { VariationTree } from '@/components/analysis/VariationTree';
import type { VariationTreeProps } from '@/components/analysis/VariationTree';
import { BoardControls as BoardControlsBase } from '@/components/board/BoardControls';
import { EngineToggleHeader } from '@/components/analysis/EngineToggleHeader';
import { EngineLines, EngineLinesSkeleton, engineLinesMinHeightPx } from '@/components/analysis/EngineLines';
import { FlawChessEngineLines } from '@/components/analysis/FlawChessEngineLines';
import { FlawChessAgreementVerdict } from '@/components/analysis/FlawChessAgreementVerdict';
import { useEngineUnsupportedNotice } from '@/components/analysis/EngineUnsupportedNotice';
import { MaiaHumanPanel } from '@/components/analysis/MaiaHumanPanel';
import { EloSelector } from '@/components/analysis/EloSelector';
import { TemperatureSelector } from '@/components/analysis/TemperatureSelector';
import type { HoveredQualityMove } from '@/components/analysis/MaiaMoveQualityBar';
import type { MoveQualityEval, EngineLine } from '@/components/analysis/MovesByRatingChart';
import { AnalysisTagsPanel } from '@/components/analysis/AnalysisTagsPanel';
import { EvalChart } from '@/components/library/EvalChart';
import { AnalysisPendingPill } from '@/components/library/AnalysisPendingPill';
import { STOCKFISH_ACCENT, MAIA_ACCENT, FLAWCHESS_ENGINE_ACCENT } from '@/lib/theme';
import { isAnalysisTabId, trackFeature } from '@/lib/analytics';
import { sideToMoveFromFen, type MoverColor } from '@/lib/liveFlaw';
import { forkPlyForOrientation, flawKey } from '@/lib/analysisTactics';
import type { RankedLine } from '@/lib/engine/types';
import type { PvLine } from '@/hooks/uciParser';
import type { NodeId } from '@/hooks/useAnalysisBoard';
import type { UseMaiaEngineState } from '@/hooks/useMaiaEngine';
import type { GameFlawCard } from '@/types/library';

/**
 * AnalysisTabs — the mobile/mid tabbed panel (Moves | Eval | Maia | FlawChess |
 * Stats) and the shared render fragments it composes.
 *
 * Several of these fragments (`VariationTreePanel`, `BoardControls`,
 * `EvalChartPanel`, `TagsPanel`, `EloSelectorPanel`, `FlawChessCard`,
 * `MoveListHeaderContent`) are also consumed by the desktop board-stage/cards
 * components `AnalysisBoardStage.tsx`/`AnalysisDesktopCards.tsx`, which import
 * from here rather than duplicating.
 */

/** Header info tooltip for the FlawChess Engine card. */
function FlawChessInfoTooltip(): ReactElement {
  return (
    <InfoPopover ariaLabel="About the FlawChess Engine" testId="flawchess-info-popover">
      <div className="max-w-xs space-y-2">
        <p>
          Stockfish shows the objectively best move, assuming perfect play. The FlawChess
          Engine instead favors moves you can realistically pull off: ones that are easier
          for a player at your level to find (along with their follow-ups), and that pay off
          against an opponent who defends imperfectly, the way real players do.
        </p>
        <p>
          It blends Stockfish's objective quality with Maia's model of how humans at a given
          rating really play, treating both sides as fallible. So it can rank a trap above
          the textbook best move, showing both numbers: "objectively +3.0, but practically
          +0.9 for you."
        </p>
      </div>
    </InfoPopover>
  );
}

// ─── VariationTreePanel ─────────────────────────────────────────────────────────

export type VariationTreePanelProps = Omit<
  VariationTreeProps,
  'initialPly' | 'pvNodeIds' | 'onPvChipClick' | 'activePvKeys' | 'pvFetchPending' | 'pvFetchError'
> & {
  /**
   * Gates the six game-mode-only VariationTree props below (initialAlignPly,
   * pvNodeIds, onPvChipClick, activePvKeys, pvFetchPending/Error) — computed
   * INSIDE this component rather than at each call site.
   */
  isGameMode: boolean;
  initialAlignPly: VariationTreeProps['initialPly'];
  pvNodeIds: NonNullable<VariationTreeProps['pvNodeIds']>;
  onPvChipClick: NonNullable<VariationTreeProps['onPvChipClick']>;
  activePvKeys: NonNullable<VariationTreeProps['activePvKeys']>;
  pvFetchPending: NonNullable<VariationTreeProps['pvFetchPending']>;
  pvFetchError: NonNullable<VariationTreeProps['pvFetchError']>;
};

// VariationTree props — shared between the desktop side panel and the mobile Moves
// tab. The mobile tab passes variant="vertical" to fill the space; props are
// otherwise identical.
export function VariationTreePanel({
  isGameMode,
  initialAlignPly,
  pvNodeIds,
  onPvChipClick,
  activePvKeys,
  pvFetchPending,
  pvFetchError,
  ...rest
}: VariationTreePanelProps): ReactElement {
  return (
    <VariationTree
      {...rest}
      initialPly={isGameMode ? initialAlignPly : undefined}
      pvNodeIds={isGameMode ? pvNodeIds : undefined}
      onPvChipClick={isGameMode ? onPvChipClick : undefined}
      activePvKeys={isGameMode ? activePvKeys : undefined}
      pvFetchPending={isGameMode ? pvFetchPending : undefined}
      pvFetchError={isGameMode ? pvFetchError : undefined}
    />
  );
}

// ─── BoardControls ──────────────────────────────────────────────────────────────

export type BoardControlsProps = {
  flat?: boolean;
  /** Icon-over-label columns for the mobile footer. */
  labels?: boolean;
  size?: 'sm' | 'wide' | 'md' | 'lg';
  onBack: () => void;
  onForward: () => void;
  onReset: () => void;
  /** Omitted on phones: the footer's More menu (`infoSlot`) holds the flip there. */
  onFlip?: () => void;
  /** Extra column at the end of the bar (the phone footer's More menu). */
  infoSlot?: ReactNode;
  canGoBack: boolean;
  canReset: boolean;
  canGoForward: boolean;
  /**
   * Fast-forward is game-mode only; this component owns the `isGameMode` gate
   * itself (rather than a caller-computed `isGameMode ? fastForward.start :
   * undefined`), same as VariationTreePanel's `isGameMode` prop.
   */
  isGameMode: boolean;
  onFastForwardStart: () => void;
  canFastForward: boolean;
};

// Board controls — shared. Desktop/mid render them under the board in
// DesktopBoardStage (flat, wide); the mobile footer passes flat with no size so the
// buttons fill the width like the main nav.
export function BoardControls({
  flat = false,
  labels = false,
  size,
  onBack,
  onForward,
  onReset,
  onFlip,
  infoSlot,
  canGoBack,
  canReset,
  canGoForward,
  isGameMode,
  onFastForwardStart,
  canFastForward,
}: BoardControlsProps): ReactElement {
  return (
    <BoardControlsBase
      onBack={onBack}
      onForward={onForward}
      onReset={onReset}
      onFlip={onFlip}
      infoSlot={infoSlot}
      canGoBack={canGoBack}
      canReset={canReset}
      canGoForward={canGoForward}
      onFastForward={isGameMode ? onFastForwardStart : undefined}
      canFastForward={canFastForward}
      flat={flat}
      labels={labels}
      size={size}
    />
  );
}

// ─── EvalChartPanel ─────────────────────────────────────────────────────────────

export type EvalChartPanelProps = {
  heightClass: string;
  highlightedPlies?: Set<number> | null;
  evalChartReady: boolean;
  evalPending: boolean;
  gameId: number | null;
  gameData: GameFlawCard | undefined;
  initialPly: number | null;
  onActivePlyChange: (ply: number | null) => void;
  evalChartPly: number | null;
  tagCommandedPly: number | null;
  tagCommandSeq: number;
};

// The eval-chart element (game mode only) — placed below the board on desktop,
// inside the Eval tab on mobile. Renders the eval chart when ready, the
// pending/leased pill while analysis is in flight, or null otherwise (free play,
// or a card with no active job).
export function EvalChartPanel({
  heightClass,
  highlightedPlies,
  evalChartReady,
  evalPending,
  gameId,
  gameData,
  initialPly,
  onActivePlyChange,
  evalChartPly,
  tagCommandedPly,
  tagCommandSeq,
}: EvalChartPanelProps): ReactElement | null {
  if (
    evalChartReady &&
    gameId != null &&
    gameData?.eval_series != null &&
    gameData.flaw_markers != null &&
    gameData.phase_transitions != null &&
    gameData.moves != null
  ) {
    return (
      <EvalChart
        gameId={gameId}
        evalSeries={gameData.eval_series}
        flawMarkers={gameData.flaw_markers}
        phaseTransitions={gameData.phase_transitions}
        moves={gameData.moves}
        heightClass={heightClass}
        initialPly={initialPly}
        flipped={gameData.user_color === 'black'}
        // User-scope the gem/great dot layer: best_move_tier is
        // position-scoped, so pass user_color to exclude the opponent's gems/greats.
        userColor={
          gameData.user_color === 'white' || gameData.user_color === 'black'
            ? gameData.user_color
            : undefined
        }
        sliderTestId="analysis-eval-chart-slider"
        disableHoverScrub
        onActivePlyChange={onActivePlyChange}
        syncPly={evalChartPly}
        commandedPly={tagCommandedPly}
        commandSeq={tagCommandSeq}
        highlightedPlies={highlightedPlies}
      />
    );
  }
  if (evalPending && gameId != null) {
    return <AnalysisPendingPill gameId={gameId} leased={gameData?.active_eval_status === 'leased'} />;
  }
  return null;
}

// ─── TagsPanel ──────────────────────────────────────────────────────────────────

export type TagsPanelProps = {
  withHighlight?: boolean;
  section?: 'panel' | 'stats' | 'tags';
  evalChartReady: boolean;
  gameData: GameFlawCard | undefined;
  mainLine: readonly NodeId[];
  openLines: Map<string, { rootNodeId: NodeId; ply: number; orientation: 'missed' | 'allowed' }>;
  goToNode: (id: NodeId) => void;
  onPvChipClick: (nodeId: NodeId, flaw: { ply: number; orientation: 'missed' | 'allowed' }) => void;
  setMoveListTopAlignSeq: Dispatch<SetStateAction<number>>;
  setTagCommandedPly: Dispatch<SetStateAction<number | null>>;
  setTagCommandSeq: Dispatch<SetStateAction<number>>;
  setTagsHighlightedPlies?: Dispatch<SetStateAction<Set<number> | null>>;
};

// The flaw-tags panel (game mode only) — MoveStats card + Missed |
// Allowed | Context tags. Cycling a cell/chip reuses the exact goToNode pattern the
// move list uses — a single call auto-syncs board + move list + eval-chart crosshair.
export function TagsPanel({
  withHighlight = false,
  section = 'panel',
  evalChartReady,
  gameData,
  mainLine,
  openLines,
  goToNode,
  onPvChipClick,
  setMoveListTopAlignSeq,
  setTagCommandedPly,
  setTagCommandSeq,
  setTagsHighlightedPlies,
}: TagsPanelProps): ReactElement | null {
  if (!evalChartReady || !gameData) return null;
  return (
    <AnalysisTagsPanel
      game={gameData}
      section={section}
      onCyclePly={(ply, orientation) => {
        // Guard for noUncheckedIndexedAccess.
        const nodeId = mainLine[ply];
        // The ply the board should rest on: a missed line forks at ply-1 (the decision
        // board), an allowed line at ply; context tags / Move Stats cells navigate to the
        // flaw ply itself.
        const restPly = orientation !== undefined ? forkPlyForOrientation(ply, orientation) : ply;
        if (orientation !== undefined && nodeId !== undefined) {
          // Missed/allowed tactic badge: unfold its sideline AND navigate to the decision
          // fork (ply-1 for missed, flaw ply for allowed). Unlike the move-list chip, the
          // tags-card badge NEVER folds an already-open line: if the sideline is
          // already unfolded, just navigate to the fork instead of toggling it shut.
          const key = flawKey({ ply, orientation });
          if (openLines.has(key)) {
            const forkNodeId = mainLine[restPly];
            if (forkNodeId !== undefined) goToNode(forkNodeId);
          } else {
            onPvChipClick(nodeId, { ply, orientation });
          }
        } else if (nodeId !== undefined) {
          goToNode(nodeId);
        }
        // Top-align the navigated move so a downward jump lands at the TOP of the move
        // list (with an unfolded sideline visible below), not clipped at the bottom.
        setMoveListTopAlignSeq((s) => s + 1);
        // Surface the eval-chart tooltip on the board's RESTING ply (the fork for a missed
        // line), NOT the raw flaw ply: the command's onActivePlyChange re-navigates the
        // board, so commanding the flaw ply would yank the cursor one move past a missed
        // line's decision fork on a repeat click.
        setTagCommandedPly(restPly);
        setTagCommandSeq((s) => s + 1);
      }}
      onHighlightChange={withHighlight ? setTagsHighlightedPlies : undefined}
    />
  );
}

// ─── EloSelectorPanel ───────────────────────────────────────────────────────────

export type EloSelectorPanelProps = {
  value: number;
  onChange: (elo: number) => void;
  defaultElo: number;
  onReset: () => void;
};

// Shared ELO slider: drives BOTH the FlawChess and Maia engines, so on desktop it
// sits BETWEEN the two cards; each mobile tab (FlawChess / Maia) renders
// its own copy since they're separate screens. The reset control snaps back to the
// players' rating once the user has dragged off it.
export function EloSelectorPanel({ value, onChange, defaultElo, onReset }: EloSelectorPanelProps): ReactElement {
  return (
    <div className="px-2 flex flex-col gap-2" data-testid="analysis-elo-selector-row">
      <EloSelector value={value} onChange={onChange} defaultElo={defaultElo} onReset={onReset} />
    </div>
  );
}

// ─── FlawChessCard ──────────────────────────────────────────────────────────────

export type FlawChessCardProps = {
  footer?: ReactNode;
  /** Mobile tab: drop the header icon to save horizontal space. */
  compact?: boolean;
  flawChessEnabled: boolean;
  setFlawChessEnabled: (enabled: boolean) => void;
  /** FlawChess lines setting (1-5): card rows and skeleton rows. */
  fcLines: number;
  selectedElo: number;
  flawChessLoading: boolean;
  reconciledRankedLines: RankedLine[];
  flawChessIsSearching: boolean;
  /** Running MCTS expansion count for the current position;
   *  0 until the first snapshot lands, resets on every FEN change. */
  flawChessNodesEvaluated: number;
  position: string;
  currentPly: number;
  boardFlipped: boolean;
  flawChessTerminalOutcome: 'checkmate' | 'draw' | null;
  onMoveClick: (uciMoves: string[]) => void;
  reconciledStockfishLine: PvLine | null;
  enginePvLines: PvLine[];
  flawChessRankedLinesForVerdict: RankedLine[];
  engineEnabled: boolean;
  rawProbBySan: Record<string, number>;
  shownSans: string[];
  onHoverMovesChange: (moves: HoveredQualityMove[] | null) => void;
  onPlayMove: (san: string) => void;
  temperature: number;
  setTemperature: (temperature: number) => void;
};

// FlawChess Engine card — a fixed-height charcoal Card stacked
// directly above MaiaHumanPanel, reused verbatim in BOTH the desktop human column
// and the mobile "FlawChess" tab (mobile-parity). `footer`: mobile passes
// the ELO slider so it sits inside the card; desktop omits it (the slider is a
// standalone row between the two cards there).
export function FlawChessCard({
  footer,
  compact = false,
  flawChessEnabled,
  setFlawChessEnabled,
  fcLines,
  selectedElo,
  flawChessLoading,
  reconciledRankedLines,
  flawChessIsSearching,
  flawChessNodesEvaluated,
  position,
  currentPly,
  boardFlipped,
  flawChessTerminalOutcome,
  onMoveClick,
  reconciledStockfishLine,
  enginePvLines,
  flawChessRankedLinesForVerdict,
  engineEnabled,
  rawProbBySan,
  shownSans,
  onHoverMovesChange,
  onPlayMove,
  temperature,
  setTemperature,
}: FlawChessCardProps): ReactElement {
  // The FlawChess Engine needs Maia; on a device that can never start it the
  // card would stay blank (or on its skeleton) forever.
  const unsupportedNotice = useEngineUnsupportedNotice('flawchess');
  return (
    <Card data-testid="analysis-flawchess-panel">
      <CardHeader size="compact" data-testid="analysis-flawchess-info" className="font-normal text-muted-foreground">
        <EngineToggleHeader
          checked={flawChessEnabled}
          onCheckedChange={setFlawChessEnabled}
          accent={FLAWCHESS_ENGINE_ACCENT}
          testId="btn-analysis-flawchess-toggle"
          ariaLabel="Toggle FlawChess Engine"
          icon={compact ? undefined : ChessKnight}
        >
          {/* ELO = the mover's rating (or the slider override), the strength the
              engine is playing at. Nodes = the running MCTS expansion
              count for this position, the FlawChess analogue of
              the Stockfish card's "Depth N" — same `> 0` gate, so it stays hidden
              until the first snapshot lands and disappears on every FEN change. */}
          FlawChess, {selectedElo} ELO
          {flawChessEnabled && flawChessNodesEvaluated > 0 ? `, ${flawChessNodesEvaluated} Nodes` : ''}
        </EngineToggleHeader>
        <FlawChessInfoTooltip />
      </CardHeader>
      <CardBody className="p-2" style={{ minHeight: engineLinesMinHeightPx(fcLines) }}>
        {unsupportedNotice ? (
          unsupportedNotice
        ) : flawChessLoading ? (
          <EngineLinesSkeleton testId="analysis-flawchess-loading" rows={fcLines} />
        ) : !flawChessEnabled ? (
          <div className="flex h-full items-center px-2 text-sm text-muted-foreground">
            FlawChess Engine off
          </div>
        ) : (
          <>
            <FlawChessEngineLines
              rankedLines={reconciledRankedLines}
              maxLines={fcLines}
              isSearching={flawChessIsSearching}
              baseFen={position}
              startPly={currentPly}
              flipped={boardFlipped}
              terminalOutcome={flawChessTerminalOutcome}
              onMoveClick={onMoveClick}
            />
            {/* Agreement verdict: the Stockfish side is the TRUE global
                reconciled argmax, falling back to enginePvLines[0] pre-grading so
                first paint still resolves. Hidden in a terminal position: the
                terminal badge above says it all. */}
            {flawChessTerminalOutcome == null && (
              <FlawChessAgreementVerdict
                flawChessLine={reconciledRankedLines[0] ?? null}
                stockfishLine={reconciledStockfishLine ?? (enginePvLines[0] ?? null)}
                flawChessRankedLines={flawChessRankedLinesForVerdict}
                engineEnabled={engineEnabled}
                elo={selectedElo}
                baseFen={position}
                rawProbBySan={rawProbBySan}
                shownSans={shownSans}
                onHoverMovesChange={onHoverMovesChange}
                onPlayMove={onPlayMove}
              />
            )}
            {/* The Human <-> Stockfish play-style slider lives at the
                bottom of the FlawChess Engine card (it only reshapes this engine's
                policy). */}
            <div className="mt-2 px-2">
              <TemperatureSelector value={temperature} onChange={setTemperature} />
            </div>
          </>
        )}
        {/* Mobile-only ELO slider inside the card; always shown, even when
            the engine is off, since it also drives the Maia surfaces. */}
        {footer !== undefined && <div className="mt-2">{footer}</div>}
      </CardBody>
    </Card>
  );
}

// ─── MoveListHeaderContent ──────────────────────────────────────────────────────

export type MoveListHeaderContentProps = {
  onOpenPasteModal: () => void;
  /** Full FEN of the position shown on the board (side to move, castling, ep, counters). */
  fen: string;
  /** Builds the PGN of the whole move tree. A callback, so the text is only built on click. */
  getPgn: () => string;
  /** Builds the relative /analysis URL of the shown position (built on click). */
  getShareUrl: () => string;
};

type CopyLabel = 'FEN' | 'PGN' | 'Link';

async function writeClipboard(text: string, label: CopyLabel): Promise<void> {
  try {
    await navigator.clipboard.writeText(text);
    toast.success(`${label} copied`);
  } catch {
    // Expected failure (clipboard permission denied, insecure context, or no
    // Clipboard API at all): tell the user, don't report to Sentry.
    toast.error(`Could not copy ${label} to the clipboard`);
  }
}

async function copyToClipboard(text: string, label: 'FEN' | 'PGN', target: 'fen-copy' | 'pgn-copy'): Promise<void> {
  trackFeature('board-tool', { target });
  await writeClipboard(text, label);
}

/**
 * Touch devices with the Web Share API get the OS share sheet; everything else
 * (desktop, including desktop browsers that do ship navigator.share) copies the link.
 */
function prefersShareSheet(): boolean {
  return (
    typeof navigator.share === 'function' &&
    typeof window.matchMedia === 'function' &&
    window.matchMedia('(pointer: coarse)').matches
  );
}

async function shareLink(path: string, viaShareSheet: boolean): Promise<void> {
  const url = new URL(path, window.location.origin).toString();
  if (!viaShareSheet) {
    trackFeature('board-tool', { target: 'link-copy' });
    await writeClipboard(url, 'Link');
    return;
  }
  trackFeature('board-tool', { target: 'link-share' });
  try {
    await navigator.share({ url });
  } catch (err) {
    // AbortError: the user dismissed the share sheet, nothing to do. Any other
    // failure (e.g. NotAllowedError without transient activation) falls back to copying.
    if (err instanceof DOMException && err.name === 'AbortError') return;
    await writeClipboard(url, 'Link');
  }
}

/**
 * The PGN/FEN items (import, copy PGN, copy FEN, share/copy link), shared by `PgnFenMenu` (desktop/mid
 * move-list header) and the phone footer's `AnalysisMoreMenu`. Available in every
 * layout, including ?game_id= game mode (the whole flow must work at 375px).
 */
export function PgnFenMenuItems({ onOpenPasteModal, fen, getPgn, getShareUrl }: MoveListHeaderContentProps): ReactElement {
  const viaShareSheet = prefersShareSheet();
  const LinkIcon = viaShareSheet ? Share2 : Link;
  return (
    <>
      <DropdownMenuItem
        data-testid="analysis-menu-import"
        onSelect={() => {
          onOpenPasteModal();
          trackFeature('board-tool', { target: 'paste-open' });
        }}
      >
        <ClipboardPaste aria-hidden="true" />
        Import PGN/FEN
      </DropdownMenuItem>
      <DropdownMenuItem
        data-testid="analysis-menu-copy-pgn"
        onSelect={() => void copyToClipboard(getPgn(), 'PGN', 'pgn-copy')}
      >
        <Copy aria-hidden="true" />
        Copy PGN
      </DropdownMenuItem>
      <DropdownMenuItem
        data-testid="analysis-menu-copy-fen"
        onSelect={() => void copyToClipboard(fen, 'FEN', 'fen-copy')}
      >
        <Copy aria-hidden="true" />
        Copy FEN
      </DropdownMenuItem>
      <DropdownMenuItem
        data-testid="analysis-menu-share-link"
        onSelect={() => void shareLink(getShareUrl(), viaShareSheet)}
      >
        <LinkIcon aria-hidden="true" />
        {viaShareSheet ? 'Share link' : 'Copy link'}
      </DropdownMenuItem>
    </>
  );
}

// The labelled PGN/FEN menu in the move-list header on desktop/mid. Phones have no
// move-list header: their footer's More menu holds the same items.
function PgnFenMenu(props: MoveListHeaderContentProps): ReactElement {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        {/* -my-1.5: the h-8 button keeps its tap target but no longer sets the header
            row height, so the Moves header matches the Stockfish/FlawChess/Maia headers
            (whose tallest content is a 20px text line). */}
        <Button variant="ghost" size="default" className="-my-1.5 ml-auto gap-1" data-testid="analysis-btn-paste">
          PGN/FEN
          <ChevronDown className="h-4 w-4" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" data-testid="analysis-pgn-fen-menu">
        <PgnFenMenuItems {...props} />
      </DropdownMenuContent>
    </DropdownMenu>
  );
}

// Move-list header row content: shared between the mid MovesTab header and the
// desktop MovesCard CardHeader.
export function MoveListHeaderContent(props: MoveListHeaderContentProps): ReactElement {
  return (
    <>
      <ArrowLeftRight className="h-4 w-4" aria-hidden />
      Moves
      <PgnFenMenu {...props} />
    </>
  );
}

// ─── HumanTab ───────────────────────────────────────────────────────────────────

export type HumanTabProps = {
  selectedElo: number;
  /** useMaiaEngine's perElo (may hold a partial ladder) — a pure pass-through to MaiaHumanPanel. */
  maiaPerElo: UseMaiaEngineState['perElo'];
  /** useMaiaEngine's isLadderComplete — passed through to MaiaHumanPanel. */
  maiaIsLadderComplete: UseMaiaEngineState['isLadderComplete'];
  playedSan: string | null;
  reconciledBestSan: string | null;
  bestSan: string | null;
  shownSans: string[];
  qualityBySanWithGem: Map<string, MoveQualityEval>;
  position: string;
  engineTopLines: EngineLine[];
  onHoverMovesChange: (moves: HoveredQualityMove[] | null) => void;
  isOpponentToMove: boolean;
  onPlayMove: (san: string) => void;
  maiaEnabled: boolean;
  setMaiaEnabled: (enabled: boolean) => void;
  eloSelector: ReactNode;
};

// The mobile "Maia" tab content — shared across every mobile tab
// layout, so this JSX isn't duplicated. The FlawChess card lives in its own
// adjacent tab (FlawChessTab) rather than here; the ELO slider sits inside the
// Maia card (as its footer) on mobile since it drives both engines.
export function HumanTab({
  selectedElo,
  maiaPerElo,
  maiaIsLadderComplete,
  playedSan,
  reconciledBestSan,
  bestSan,
  shownSans,
  qualityBySanWithGem,
  position,
  engineTopLines,
  onHoverMovesChange,
  isOpponentToMove,
  onPlayMove,
  maiaEnabled,
  setMaiaEnabled,
  eloSelector,
}: HumanTabProps): ReactElement {
  return (
    <TabsContent value="human" className="min-h-0 overflow-y-auto thin-scrollbar">
      <div className="flex flex-col gap-3 px-3">
        <MaiaHumanPanel
          selectedElo={selectedElo}
          perElo={maiaPerElo}
          isLadderComplete={maiaIsLadderComplete}
          playedSan={playedSan}
          // The chart's emphasized stroke follows the SAME
          // reconciled Best the quality color/label/verdict designate, not the
          // raw free-run pick (raw bestSan still feeds selectCandidatesByMass
          // above so the free-run pick stays plotted).
          bestSan={reconciledBestSan ?? bestSan}
          shownSans={shownSans}
          qualityBySan={qualityBySanWithGem}
          mover={sideToMoveFromFen(position) as MoverColor}
          engineTopLines={engineTopLines}
          onHoverMovesChange={onHoverMovesChange}
          isOpponentToMove={isOpponentToMove}
          onPlayMove={onPlayMove}
          enabled={maiaEnabled}
          onToggleEnabled={setMaiaEnabled}
          compact
          footer={eloSelector}
        />
      </div>
    </TabsContent>
  );
}

// ─── FlawChessTab ───────────────────────────────────────────────────────────────

export type FlawChessTabProps = {
  flawChessCard: ReactNode;
};

// The mobile "FlawChess" tab content — the FlawChess Engine card, in its own tab to
// the right of the Maia tab. The ELO slider sits inside the card (as its footer) on
// mobile, since this is a separate screen from the Maia tab.
export function FlawChessTab({ flawChessCard }: FlawChessTabProps): ReactElement {
  return (
    <TabsContent value="flawchess" className="min-h-0 overflow-y-auto thin-scrollbar">
      <div className="flex flex-col gap-3 px-3">{flawChessCard}</div>
    </TabsContent>
  );
}

// ─── MobileEngineLines ──────────────────────────────────────────────────────────

export type MobileEngineLinesProps = {
  /** Stockfish lines setting (1-5): rows and skeleton rows, no mobile cap. */
  sfLines: number;
  engineLoading: boolean;
  engineEnabled: boolean;
  reconciledPvLines: PvLine[];
  isAnalyzing: boolean;
  currentPly: number;
  position: string;
  boardFlipped: boolean;
  onMoveClick: (uciMoves: string[]) => void;
};

// Mobile Stockfish PV lines, without the info-card header. Mirrors the desktop
// `analysis-engine-card` body's loading -> off -> lines branches. Shown at the top
// of the Eval tab in every mobile layout.
export function MobileEngineLines({
  sfLines,
  engineLoading,
  engineEnabled,
  reconciledPvLines,
  isAnalyzing,
  currentPly,
  position,
  boardFlipped,
  onMoveClick,
}: MobileEngineLinesProps): ReactElement {
  return (
    <div className="shrink-0 px-2" data-testid="analysis-engine-lines-mobile">
      {engineLoading ? (
        <EngineLinesSkeleton testId="analysis-engine-loading" rows={sfLines} compact />
      ) : !engineEnabled ? (
        <div className="flex h-full items-center px-2 text-sm text-muted-foreground">Engine off</div>
      ) : (
        // Reconciled top-N over the full grading union, mobile parity
        // with the desktop card (CLAUDE.md mobile-parity rule).
        <EngineLines
          pvLines={reconciledPvLines}
          maxLines={sfLines}
          isAnalyzing={isAnalyzing}
          startPly={currentPly}
          baseFen={position}
          flipped={boardFlipped}
          onMoveClick={onMoveClick}
          compact
        />
      )}
    </div>
  );
}

// ─── EvalTab ────────────────────────────────────────────────────────────────────

export type EvalTabProps = {
  mobileEngineLines: ReactNode;
  evalChartReady: boolean;
  evalPending: boolean;
  evalChartPanel: ReactNode;
  tagsPanel: ReactNode;
};

// The mobile "Eval" tab content — Stockfish PV lines on top, the eval chart below,
// then the tactics card at the bottom. All game-mode only; evalChartPanel returns
// null in free play / before the game loads, and the tags section only renders once
// analysis lands (evalChartReady), leaving just the engine lines otherwise.
export function EvalTab({
  mobileEngineLines,
  evalChartReady,
  evalPending,
  evalChartPanel,
  tagsPanel,
}: EvalTabProps): ReactElement {
  return (
    <TabsContent value="eval" className="min-h-0 overflow-x-hidden overflow-y-auto thin-scrollbar">
      <div className="flex flex-col gap-2 pt-1">
        {mobileEngineLines}
        {(evalChartReady || evalPending) && <div className="px-3">{evalChartPanel}</div>}
        {evalChartReady && <div className="px-3">{tagsPanel}</div>}
      </div>
    </TabsContent>
  );
}

// ─── MovesTab ───────────────────────────────────────────────────────────────────

export type MovesTabProps = {
  moveListKey: string;
  /** Header row content; null drops the header (mobile, where the PGN/FEN menu sits under the SF eval bar). */
  moveListHeaderContent: ReactNode;
  variationTree: ReactNode;
};

// The mobile "Moves" tab content — an optional CardHeader (carrying the PGN/FEN
// menu; mid only, mobile passes null to save vertical space) over the vertical variation tree in a charcoal container, matching the
// surrounding tab surfaces. Shared across the mobile tab layouts and the mid-range
// right column.
//
// Bug fix (bot-game live analysis): when the live poll lands analysis on a game the
// user is viewing on the Moves tab, the move-quality icons did NOT appear in place
// on mobile — only switching tabs (a Radix unmount/remount) surfaced them. Keying
// the subtree on the analysis-ready transition (moveListKey) reproduces that
// remount exactly when analysis lands, so the icons show without a manual tab
// switch.
export function MovesTab({ moveListKey, moveListHeaderContent, variationTree }: MovesTabProps): ReactElement {
  return (
    <TabsContent value="moves" className="flex min-h-0 flex-1 flex-col pb-2">
      <div key={moveListKey} className="charcoal-texture flex min-h-0 flex-1 flex-col rounded-md">
        {moveListHeaderContent != null && (
          <CardHeader size="compact" data-testid="analysis-movelist-header" className="rounded-t-md">
            {moveListHeaderContent}
          </CardHeader>
        )}
        {variationTree}
      </div>
    </TabsContent>
  );
}

// ─── StatsTab ───────────────────────────────────────────────────────────────────

export type StatsTabProps = {
  evalChartReady: boolean;
  tagsPanel: ReactNode;
  evalPending: boolean;
  gameId: number | null;
  leased: boolean;
};

// The mobile "Stats" tab content — the MoveStats / accuracy card (game mode only).
// While analysis is still in flight the tab shows the SAME Analyzing pill the Eval
// tab uses, then swaps to the panel once evals land — so the tab is present the
// whole time instead of only popping into existence once evals arrive.
export function StatsTab({ evalChartReady, tagsPanel, evalPending, gameId, leased }: StatsTabProps): ReactElement {
  return (
    <TabsContent value="stats" className="min-h-0 overflow-y-auto thin-scrollbar">
      <div className="px-2 pt-1">
        {evalChartReady ? (
          tagsPanel
        ) : evalPending && gameId != null ? (
          <AnalysisPendingPill gameId={gameId} leased={leased} />
        ) : null}
      </div>
    </TabsContent>
  );
}

// ─── AnalysisTabs (container) ───────────────────────────────────────────────────

export type AnalysisTabsProps = {
  evalChartReady: boolean;
  evalPending: boolean;
  movesTab: ReactNode;
  evalTab: ReactNode;
  humanTab: ReactNode;
  flawChessTab: ReactNode;
  statsTab: ReactNode;
  /** The two-column layout: the strip is as tall as the row above the board, so the
   *  tab content starts at the board's top edge. */
  alignToBoard?: boolean;
};

/** Padding and gap around the tab strip. Aligned: no top padding, so the 32px strip and the 4px
 *  gap make up the 36px above the board (BOARD_HEADER_ROW_MIN_CLASS plus its 8px gap, see
 *  AnalysisBoardStage.tsx). */
const TABS_SPACING_CLASS = 'gap-2 pt-2';
const TABS_SPACING_ALIGNED_CLASS = 'gap-1';

/**
 * Tab trigger classes: the icons hide (and the padding tightens) once the strip is narrower
 * than its tabs need, so the labels stay readable. Bug fix: the last tab overflowed a 360px
 * phone and the two-column layout (the panel is about 285px wide at 816px), and the page
 * scrolled sideways. The threshold is icons plus padding (28px per tab) plus the labels, in
 * `em` of the TabsList (the container, `text-sm`), which is larger at the phone type scale.
 * Literal classes: Tailwind scans the source.
 */
const FOUR_TABS_TRIGGER_CLASS =
  'gap-1 px-1 @max-[calc(112px+12.2em)]:px-0.5 @max-[calc(112px+12.2em)]:[&_svg]:hidden';
/** With the Stats tab. */
const FIVE_TABS_TRIGGER_CLASS =
  'gap-1 px-1 @max-[calc(140px+14.5em)]:px-0.5 @max-[calc(140px+14.5em)]:[&_svg]:hidden';

// The full tabbed panel (Moves | Eval | Maia | FlawChess [| Stats]) — the mobile
// takeover's whole body AND the mid-range layout's right column (both reuse it
// verbatim; only one layout tree renders at a time, so the Tabs mount exactly
// once). Needs a height-bounded flex parent so each tab's internal scroller
// resolves. The Stats trigger/content render whenever the game is analyzed OR
// still being analyzed (evalChartReady || evalPending) — present with an
// Analyzing pill during analysis, then the panel once evals land; free play / idle
// unanalyzed games omit them, and the Tabs subtree never remounts across the
// transition (no cursor/variation-tree loss).
export function AnalysisTabs({
  evalChartReady,
  evalPending,
  movesTab,
  evalTab,
  humanTab,
  flawChessTab,
  statsTab,
  alignToBoard = false,
}: AnalysisTabsProps): ReactElement {
  const hasStatsTab = evalChartReady || evalPending;
  const triggerClass = hasStatsTab ? FIVE_TABS_TRIGGER_CLASS : FOUR_TABS_TRIGGER_CLASS;
  return (
    // Radix fires onValueChange on user selection only, never on mount.
    <Tabs
      defaultValue="moves"
      onValueChange={(tab) => {
        if (isAnalysisTabId(tab)) trackFeature('tab-switch', { target: tab });
      }}
      className={cn(
        'flex min-h-0 flex-1 flex-col px-2',
        alignToBoard ? TABS_SPACING_ALIGNED_CLASS : TABS_SPACING_CLASS,
      )}
    >
      <TabsList variant="underline" className="@container w-full shrink-0 text-sm">
        <TabsTrigger value="moves" data-testid="analysis-tab-moves" className={triggerClass}>
          <ArrowLeftRight aria-hidden="true" />
          Moves
        </TabsTrigger>
        {/* Engine-colored tab nav: Eval = Stockfish blue, Maia = violet, FlawChess =
            gold — matching each surface's accent (theme.ts). */}
        <TabsTrigger value="eval" data-testid="analysis-tab-eval" className={triggerClass} style={{ color: STOCKFISH_ACCENT }}>
          <Cpu aria-hidden="true" />
          Eval
        </TabsTrigger>
        <TabsTrigger value="human" data-testid="analysis-tab-human" className={triggerClass} style={{ color: MAIA_ACCENT }}>
          <User aria-hidden="true" />
          Maia
        </TabsTrigger>
        <TabsTrigger
          value="flawchess"
          data-testid="analysis-tab-flawchess"
          className={triggerClass}
          style={{ color: FLAWCHESS_ENGINE_ACCENT }}
        >
          <ChessKnight aria-hidden="true" />
          FlawChess
        </TabsTrigger>
        {hasStatsTab && (
          <TabsTrigger value="stats" data-testid="analysis-tab-stats" className={triggerClass}>
            <ChartNoAxesColumn aria-hidden="true" />
            Stats
          </TabsTrigger>
        )}
      </TabsList>
      {movesTab}
      {evalTab}
      {humanTab}
      {flawChessTab}
      {hasStatsTab && statsTab}
    </Tabs>
  );
}

