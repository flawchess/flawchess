import type { Dispatch, ReactElement, ReactNode, SetStateAction } from 'react';
import { ArrowLeftRight, ChartNoAxesColumn, ClipboardPaste, Copy, Cpu, Link, Share2, User } from 'lucide-react';
import { toast } from 'sonner';
import { Card, CardHeader, CardBody } from '@/components/ui/card';
import { DropdownMenuItem } from '@/components/ui/dropdown-menu';
import { InfoPopover } from '@/components/ui/info-popover';
import { cn } from '@/lib/utils';
import { Tabs, TabsList, TabsTrigger, TabsContent } from '@/components/ui/tabs';
import { VariationTree } from '@/components/analysis/VariationTree';
import type { VariationTreeProps } from '@/components/analysis/VariationTree';
import { BoardControls as BoardControlsBase } from '@/components/board/BoardControls';
import { EngineLines, EngineLinesSkeleton, engineLinesMinHeightPx } from '@/components/analysis/EngineLines';
import { FlawChessEngineLines } from '@/components/analysis/FlawChessEngineLines';
import { FlawChessAgreementVerdict } from '@/components/analysis/FlawChessAgreementVerdict';
import { useEngineUnsupportedNotice } from '@/components/analysis/EngineUnsupportedNotice';
import { MaiaHumanPanel } from '@/components/analysis/MaiaHumanPanel';
import { EloSelector } from '@/components/analysis/EloSelector';
import { EngineToggleHeader } from '@/components/analysis/EngineToggleHeader';
import { TemperatureSelector } from '@/components/analysis/TemperatureSelector';
import type { HoveredQualityMove } from '@/components/analysis/MaiaMoveQualityBar';
import type { MoveQualityEval, EngineLine } from '@/components/analysis/MovesByRatingChart';
import { AnalysisTagsPanel } from '@/components/analysis/AnalysisTagsPanel';
import { EVAL_CHART_SLIDER_HEIGHT_CLASS, EvalChart } from '@/components/library/EvalChart';
import { AnalysisPendingPill } from '@/components/library/AnalysisPendingPill';
import { FlawChessIcon } from '@/components/icons/FlawChessIcon';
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
 * AnalysisTabs — the tabbed panel and the shared render fragments it composes. Phones
 * (<768px) get Moves | Eval | Maia | FlawChess | Stats; the two-column layout (768px and up)
 * gets a pinned Stockfish strip above Moves | Maia | FlawChess | Stats, with the eval chart
 * merged into the Moves tab (Phase 267).
 *
 * `BoardControls`, `VariationTreePanel` and `MoveListHeaderContent` are also used by the page,
 * which imports them from here.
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

// VariationTree props for the Moves tab (variant="vertical" fills the space).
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
  size?: 'sm' | 'wide' | 'md' | 'lg' | 'tile';
  onBack: () => void;
  onForward: () => void;
  onReset: () => void;
  /** Extra column at the end of the bar: the More menu, which holds the flip in every layout. */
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

// Board controls — shared. From lg they are the right panel's pinned footer (tile); the
// phone footer passes flat with no size so the buttons fill the width like the main nav.
export function BoardControls({
  flat = false,
  labels = false,
  size,
  onBack,
  onForward,
  onReset,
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

// The eval-chart element (game mode only) — in the Moves tab of the two-column layout, inside
// the Eval tab on phones. Renders the eval chart when ready, the
// pending/leased pill while analysis is in flight, or null otherwise (free play,
// or a card with no active job).
export function EvalChartPanel({
  heightClass,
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
        initialFen={gameData.initial_fen}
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
        noInitialTooltip
        onActivePlyChange={onActivePlyChange}
        syncPly={evalChartPly}
        commandedPly={tagCommandedPly}
        commandSeq={tagCommandSeq}
      />
    );
  }
  if (evalPending && gameId != null) {
    // The chart's height (plot and slider) from the start, so nothing moves when it lands. In the
    // phones' Eval tab the badge is at the top: on a short screen the middle of the slot is below the fold.
    return (
      <div data-testid="analysis-eval-chart-pending" className="relative">
        <div className={heightClass} />
        <div className={EVAL_CHART_SLIDER_HEIGHT_CLASS} />
        <div className="absolute inset-0 flex items-start justify-center trainside:items-center">
          <AnalysisPendingPill gameId={gameId} leased={gameData?.active_eval_status === 'leased'} />
        </div>
      </div>
    );
  }
  return null;
}

// ─── TagsPanel ──────────────────────────────────────────────────────────────────

export type TagsPanelProps = {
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
};

// The flaw-tags panel (game mode only) — MoveStats card + Missed |
// Allowed | Context tags. Cycling a cell/chip reuses the exact goToNode pattern the
// move list uses — a single call auto-syncs board + move list + eval-chart crosshair.
// Chip hover no longer highlights eval-chart markers: the chart and the chips sit on
// different tabs since Phase 267 (D-11, accepted loss).
export function TagsPanel({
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

// FlawChess Engine card — a charcoal Card filling the FlawChess tab in both layouts, its header
// carrying the switch (also in Settings), the ELO and node count, and the info icon. `footer`:
// the ELO slider, inside the card.
export function FlawChessCard({
  footer,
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
    // flex-1 on the card and the body: the ELO slider sits at the tab's foot, at the same
    // height as on the Maia tab.
    <Card className="flex min-h-0 flex-1 flex-col" data-testid="analysis-flawchess-panel">
      <CardHeader size="compact" data-testid="analysis-flawchess-info" className="font-normal text-muted-foreground">
        <EngineToggleHeader
          checked={flawChessEnabled}
          onCheckedChange={setFlawChessEnabled}
          accent={FLAWCHESS_ENGINE_ACCENT}
          testId="btn-analysis-flawchess-toggle"
          ariaLabel="Toggle FlawChess Engine"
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
      <CardBody
        className="min-h-0 flex-1 overflow-y-auto p-2 thin-scrollbar"
        style={{ minHeight: engineLinesMinHeightPx(fcLines) }}
      >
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
      </CardBody>
      {/* The ELO slider, below the scrolling body so it stays in view (Phase 267 UAT);
          always shown, even when the engine is off, since it also drives Maia. */}
      {footer !== undefined && <div className="shrink-0 px-2 pb-2">{footer}</div>}
    </Card>
  );
}

// ─── PGN/FEN menu items ─────────────────────────────────────────────────────────

export type PgnFenMenuItemsProps = {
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
 * The PGN/FEN items (import, copy PGN, copy FEN, share/copy link) of the board controls'
 * `AnalysisMoreMenu`. Available in every layout, including ?game_id= game mode (the whole
 * flow must work at 375px).
 */
export function PgnFenMenuItems({ onOpenPasteModal, fen, getPgn, getShareUrl }: PgnFenMenuItemsProps): ReactElement {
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

// Move-list header row content: the MovesTab card header from lg. Title only: the PGN/FEN
// items live in the board controls' More menu (AnalysisMoreMenu) in every layout.
export function MoveListHeaderContent(): ReactElement {
  return (
    <>
      <ArrowLeftRight className="h-4 w-4" aria-hidden />
      Moves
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
    // A flex chain down to the card bounds its height, so the card's body scrolls under a
    // fixed ELO slider instead of the whole tab scrolling (Phase 267 UAT). The tab's own
    // overflow stays as a fallback for heights below the card's footer. flex-1 down the
    // chain: the card fills the tab, so the chart can size from it.
    // No horizontal padding: the card spans the full tab width, like the Moves card and the
    // board controls (Phase 267 UAT).
    <TabsContent value="human" className="flex min-h-0 flex-col overflow-y-auto thin-scrollbar">
      <div className="flex min-h-0 flex-1 flex-col gap-3">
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
    // Same flex chain as HumanTab: the card body scrolls under the fixed ELO slider.
    <TabsContent value="flawchess" className="flex min-h-0 flex-col overflow-y-auto thin-scrollbar">
      <div className="flex min-h-0 flex-1 flex-col gap-3">{flawChessCard}</div>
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
  /** Header row content; null drops the header (phone frame, where the tab bar names the tab). */
  moveListHeaderContent: ReactNode;
  variationTree: ReactNode;
  /** Two-column layout: the eval chart (or the Analyzing pill) at the card's bottom, under the
   *  move-info strip, so it stays put while the strip grows and shrinks. Null on
   *  phones (their Eval tab holds it), in free play and on an unanalyzed game (D-03, D-10). */
  evalChart: ReactNode;
  /** The move-info strip (ExplainBar), under the move list in every layout (D-04); the card's
   *  footer on phones, above the eval chart in the two-column layout. */
  footer: ReactNode;
};

// The "Moves" tab content: a charcoal card with an optional CardHeader (from lg only), the vertical variation tree (flexible height),
// the move-info strip, and the eval chart at the bottom (two-column layout). Shared by both layouts.
//
// Bug fix (bot-game live analysis): when the live poll lands analysis on a game the
// user is viewing on the Moves tab, the move-quality icons did NOT appear in place
// on mobile — only switching tabs (a Radix unmount/remount) surfaced them. Keying
// the subtree on the analysis-ready transition (moveListKey) reproduces that
// remount exactly when analysis lands, so the icons show without a manual tab
// switch.
export function MovesTab({
  moveListKey,
  moveListHeaderContent,
  variationTree,
  evalChart,
  footer,
}: MovesTabProps): ReactElement {
  return (
    <TabsContent value="moves" className="flex min-h-0 flex-1 flex-col pb-2">
      <div
        key={moveListKey}
        data-testid="analysis-movelist-card"
        className="charcoal-texture flex min-h-0 flex-1 flex-col rounded-md"
      >
        {moveListHeaderContent != null && (
          <CardHeader size="compact" data-testid="analysis-movelist-header" className="rounded-t-md">
            {moveListHeaderContent}
          </CardHeader>
        )}
        {variationTree}
        {/* The strip and the chart on the header's lighter band, so they read as the card's
            footer, apart from the move list (owner, 2026-12-02). */}
        <div data-testid="analysis-movelist-footer" className="flex shrink-0 flex-col bg-card-band">
          {footer}
          {evalChart != null && (
            // Under the strip, at the card's bottom: the strip grows by its Best / Punish row on a
            // mistake or blunder, and above it the chart jumped by that row on every such move.
            // No overflow clip: the slider thumb's overhang fits in the px-3 padding, and clipping
            // one axis would make the other scroll, cutting off the chart's ply tooltip.
            <div data-testid="analysis-eval-chart" className="shrink-0 border-t border-border px-3 pt-2">
              {evalChart}
            </div>
          )}
        </div>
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
  /** The statistics of a Sparring game (Phase 288 D-78); null for every other game. */
  sparringCard: ReactNode | null;
};

// The "Stats" tab content (game mode only): a Sparring game's own statistics, the accuracy table, plus the Missed/Allowed/Context
// chips in the two-column layout (phones keep the chips in their Eval tab).
// While analysis is still in flight the tab shows the SAME Analyzing pill the Eval
// tab uses, then swaps to the panel once evals land — so the tab is present the
// whole time instead of only popping into existence once evals arrive.
export function StatsTab({
  evalChartReady,
  tagsPanel,
  evalPending,
  gameId,
  leased,
  sparringCard,
}: StatsTabProps): ReactElement {
  return (
    <TabsContent value="stats" className="min-h-0 overflow-y-auto thin-scrollbar">
      {/* No horizontal padding: full tab width, like the Moves card (Phase 267 UAT). */}
      <div className="space-y-2 pt-1">
        {sparringCard}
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
  /** The game has statistics of its own, which need no analysis (a Sparring game, D-78). */
  hasGameStats: boolean;
  movesTab: ReactNode;
  /** Phones only; null in the two-column layout, which has no Eval tab (D-03). */
  evalTab: ReactNode | null;
  humanTab: ReactNode;
  flawChessTab: ReactNode;
  statsTab: ReactNode;
  /** Two-column layout: the Stockfish strip, pinned above the tab bar. Mounted outside every
   *  TabsContent, so it shows on every tab and never remounts on a tab switch (D-02). */
  pinnedStrip?: ReactNode;
  /** From lg: the board controls, pinned under the tab content at the bottom of the panel, like
   *  chess.com. Mounted outside every TabsContent, so they stay put on a tab switch (Phase 267
   *  UAT; below lg they are the phone footer). */
  pinnedFooter?: ReactNode;
};

/** Padding and gap around the tab bar. With the pinned strip the panel starts at the top of the
 *  board column, so it has no top padding. */
const TABS_SPACING_CLASS = 'gap-2 pt-2';
const TABS_SPACING_PINNED_CLASS = 'gap-2';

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
/** The two-column layout's sets, without the Eval tab (its label is about 1.9em). */
const THREE_TABS_NO_EVAL_TRIGGER_CLASS =
  'gap-1 px-1 @max-[calc(84px+10.3em)]:px-0.5 @max-[calc(84px+10.3em)]:[&_svg]:hidden';
const FOUR_TABS_NO_EVAL_TRIGGER_CLASS =
  'gap-1 px-1 @max-[calc(112px+12.6em)]:px-0.5 @max-[calc(112px+12.6em)]:[&_svg]:hidden';

function triggerClassFor(hasEvalTab: boolean, hasStatsTab: boolean): string {
  if (hasEvalTab) return hasStatsTab ? FIVE_TABS_TRIGGER_CLASS : FOUR_TABS_TRIGGER_CLASS;
  return hasStatsTab ? FOUR_TABS_NO_EVAL_TRIGGER_CLASS : THREE_TABS_NO_EVAL_TRIGGER_CLASS;
}

// The full tabbed panel — the phone takeover's whole body AND the two-column layout's right
// column (only one layout tree renders at a time, so the Tabs mount exactly once). Needs a height-bounded flex parent so each tab's internal scroller
// resolves. The Stats trigger/content render whenever the game is analyzed OR
// still being analyzed (evalChartReady || evalPending), or has statistics of its own — present with an
// Analyzing pill during analysis, then the panel once evals land; free play / idle
// unanalyzed games omit them, and the Tabs subtree never remounts across the
// transition (no cursor/variation-tree loss).
export function AnalysisTabs({
  evalChartReady,
  evalPending,
  hasGameStats,
  movesTab,
  evalTab,
  humanTab,
  flawChessTab,
  statsTab,
  pinnedStrip,
  pinnedFooter,
}: AnalysisTabsProps): ReactElement {
  const hasStatsTab = evalChartReady || evalPending || hasGameStats;
  const hasEvalTab = evalTab !== null;
  const triggerClass = triggerClassFor(hasEvalTab, hasStatsTab);
  return (
    // Radix fires onValueChange on user selection only, never on mount.
    <Tabs
      defaultValue="moves"
      onValueChange={(tab) => {
        if (isAnalysisTabId(tab)) trackFeature('tab-switch', { target: tab });
      }}
      className={cn(
        'flex min-h-0 flex-1 flex-col px-2',
        pinnedStrip !== undefined ? TABS_SPACING_PINNED_CLASS : TABS_SPACING_CLASS,
      )}
    >
      {pinnedStrip !== undefined && (
        <div data-testid="analysis-stockfish-strip" className="shrink-0">
          {pinnedStrip}
        </div>
      )}
      <TabsList variant="underline" className="@container w-full shrink-0 text-sm">
        <TabsTrigger value="moves" data-testid="analysis-tab-moves" className={triggerClass}>
          <ArrowLeftRight aria-hidden="true" />
          Moves
        </TabsTrigger>
        {/* Engine-colored tab nav: Eval = Stockfish blue, Maia = violet, FlawChess =
            gold — matching each surface's accent (theme.ts). */}
        {hasEvalTab && (
          <TabsTrigger value="eval" data-testid="analysis-tab-eval" className={triggerClass} style={{ color: STOCKFISH_ACCENT }}>
            <Cpu aria-hidden="true" />
            Eval
          </TabsTrigger>
        )}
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
          <FlawChessIcon aria-hidden="true" />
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
      {hasEvalTab && evalTab}
      {humanTab}
      {flawChessTab}
      {hasStatsTab && statsTab}
      {pinnedFooter !== undefined && (
        <div data-testid="analysis-board-controls" className="shrink-0">
          {pinnedFooter}
        </div>
      )}
    </Tabs>
  );
}

