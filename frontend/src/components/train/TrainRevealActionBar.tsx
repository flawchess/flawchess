/**
 * TrainRevealActionBar — the action controls of the Train reveal. Rewind
 * (keeps sidelines), back and forward, then Analyze and Next. There is no flip:
 * the board always faces the user's side on a solution screen (Phase 249 UAT; the
 * desktop flip tile gave way to Analyze).
 *
 * Phones, foldables and tablets get one bar (`TrainRevealActionBar`) in the fixed
 * bottom bar (`MobileBottomBar` renders it from the published
 * `mobileBoardControls` payload). Desktop splits it across the sidebar:
 * `TrainRevealControlsRow` (the board-control tiles plus an Analyze tile) between the line
 * chips and the move list, and `TrainRevealFooter` (Next, the column's full width) at the
 * foot of the column.
 *
 * Analyze is an internal router Link: its analytics event fires from the
 * click handler (`onAnalyzeClick`), never through `data-umami-event`, which
 * would downgrade the client-side navigation to a full page reload
 * (frontend/CLAUDE.md).
 */
import type { ReactElement } from 'react';
import { Link } from 'react-router';
import { ArrowRight, Search } from 'lucide-react';
import {
  BoardControls,
  LABELLED_BUTTON_CLASS,
  TILE_BUTTON_CLASS,
  TILE_BUTTON_VARIANT,
} from '@/components/board/BoardControls';
import { Button } from '@/components/ui/button';
import { TOUR_SPOTLIGHT_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

interface RevealControlsProps {
  onRewind: () => void;
  onBack: () => void;
  onForward: () => void;
  canRewind: boolean;
  canGoBack: boolean;
  canGoForward: boolean;
  className?: string;
}

interface RevealNavProps extends RevealControlsProps {
  /** The Analyze target (own source game or the puzzle position); null renders no Analyze. */
  analyzeTo: string | null;
  onAnalyzeClick: () => void;
  /** The reveal tour's Analyze step spotlights the Analyze
   * button alone, not the whole bar, in the page flow and the fixed phone bar. */
  spotlightAnalyze?: boolean;
  /**
   * Analyze opens in a new tab. Threat Check's solution is not cached for the browser's Back
   * (273 D-40), so leaving the tab would lose the drill's place.
   */
  analyzeNewTab?: boolean;
}

/** The link attributes of an Analyze that opens a new tab, else none. */
function analyzeTabProps(newTab: boolean): { target?: string; rel?: string } {
  return newTab ? { target: '_blank', rel: 'noopener noreferrer' } : {};
}

export interface TrainRevealActionBarProps extends RevealNavProps {
  onNext: () => void;
}


type AnalyzeLinkProps = Pick<RevealNavProps, 'analyzeTo' | 'onAnalyzeClick' | 'spotlightAnalyze' | 'analyzeNewTab'>;

/** The Analyze tile's share of the row: wider than a control tile so its label fits beside
 *  the icon (about 125px of the ~365px desktop column). */
const ANALYZE_TILE_CLASS = 'flex-[1.6] gap-1.5 px-2';

/** Desktop controls row: Analyze as one more tile, labelled, at the end of the bar. */
function TileAnalyze({
  analyzeTo,
  onAnalyzeClick,
  spotlightAnalyze = false,
  analyzeNewTab = false,
}: AnalyzeLinkProps): ReactElement | null {
  if (analyzeTo === null) return null;
  return (
    <Button
      asChild
      variant={TILE_BUTTON_VARIANT}
      className={cn(TILE_BUTTON_CLASS, ANALYZE_TILE_CLASS, spotlightAnalyze && TOUR_SPOTLIGHT_CLASS)}
    >
      <Link
        to={analyzeTo}
        data-testid="btn-train-analyze"
        aria-label="Analyze this position"
        onClick={onAnalyzeClick}
        {...analyzeTabProps(analyzeNewTab)}
      >
        <Search className="size-5" strokeWidth={2.5} aria-hidden="true" />
        <span className="text-sm">Analyze</span>
      </Link>
    </Button>
  );
}

/** Desktop sidebar: the board-control tiles and the Analyze tile, between the line chips and
 *  the move list they step. */
export function TrainRevealControlsRow({
  onRewind,
  onBack,
  onForward,
  canRewind,
  canGoBack,
  canGoForward,
  className,
  ...analyze
}: RevealControlsProps & AnalyzeLinkProps): ReactElement {
  return (
    <div data-testid="train-reveal-controls-row" className={cn('flex items-center', className)}>
      <BoardControls
        size="tile"
        onReset={onRewind}
        onBack={onBack}
        onForward={onForward}
        canReset={canRewind}
        canGoBack={canGoBack}
        canGoForward={canGoForward}
        infoSlot={<TileAnalyze {...analyze} />}
        className="min-w-0 flex-1"
      />
    </div>
  );
}

/** Desktop sidebar: Next alone at the foot of the column, its full width (Analyze is a tile in
 *  the controls row). */
export function TrainRevealFooter({
  onNext,
  className,
}: {
  onNext: () => void;
  className?: string;
}): ReactElement {
  return (
    <div data-testid="train-reveal-actions-footer" className={cn('flex w-full items-center', className)}>
      <Button variant="default" className="h-8 w-full" data-testid="btn-train-next" onClick={onNext}>
        Next
      </Button>
    </div>
  );
}

export function TrainRevealActionBar(props: TrainRevealActionBarProps): ReactElement {
  const {
    onRewind,
    onBack,
    onForward,
    canRewind,
    canGoBack,
    canGoForward,
    analyzeTo,
    onAnalyzeClick,
    onNext,
    spotlightAnalyze = false,
    analyzeNewTab = false,
    className,
  } = props;
  // Phone bottom bar: Analyze reads as one more board-control column, the same
  // ghost icon-over-label shape as Start/Back/Fwd. It rides in the controls'
  // own row (infoSlot) so all columns share the width equally.
  const labelledAnalyze = analyzeTo !== null && (
    <Button
      asChild
      variant="ghost"
      className={cn(LABELLED_BUTTON_CLASS, 'hover:bg-accent', spotlightAnalyze && TOUR_SPOTLIGHT_CLASS)}
    >
      <Link
        to={analyzeTo}
        data-testid="btn-train-analyze"
        aria-label="Analyze this position"
        onClick={onAnalyzeClick}
        {...analyzeTabProps(analyzeNewTab)}
      >
        <Search className="h-5 w-5" />
        <span className="text-sm">Analyze</span>
      </Link>
    </Button>
  );
  // Next is the last column in the same shape, filled as the bar's one primary action.
  const labelledNext = (
    <Button
      variant="default"
      className={LABELLED_BUTTON_CLASS}
      data-testid="btn-train-next"
      onClick={onNext}
    >
      <ArrowRight className="h-5 w-5" aria-hidden="true" />
      <span className="text-sm">Next</span>
    </Button>
  );
  return (
    <div
      data-testid="train-reveal-action-bar"
      className={cn('flex items-center', className)}
    >
      <BoardControls
        flat
        labels
        forwardLabel="Fwd"
        onReset={onRewind}
        onBack={onBack}
        onForward={onForward}
        canReset={canRewind}
        canGoBack={canGoBack}
        canGoForward={canGoForward}
        infoSlot={
          <>
            {labelledAnalyze}
            {labelledNext}
          </>
        }
        className="min-w-0 flex-1"
      />
    </div>
  );
}
