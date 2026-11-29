/**
 * MaiaHumanPanel — the "human" surface bundle for the analysis page: a charcoal
 * Card whose body holds the Moves-by-Rating chart and the move-quality bar, and whose
 * footer row (the ELO slider) stays in view while the body scrolls.
 *
 * Header "<switch> Human Move Probability <info>" in every layout: the title and the info
 * icon tell a new user what the chart is (owner, Phase 267 UAT, after a headerless trial
 * below lg). The switch shows when the caller wires `onToggleEnabled`; the Settings Maia
 * card holds the same switch. The info tooltip carries the compact Maia attribution: it
 * links to the maia3 source repo (the AGPL offer-source, in shortened form) and to
 * maiachess.com. The formal AGPL-3.0 notice lives in the README/LICENSE.
 *
 * Rendered by the Maia tab (HumanTab) in both layouts.
 */
import { MovesByRatingChart } from '@/components/analysis/MovesByRatingChart';
import type { MoveQualityEval, EngineLine } from '@/components/analysis/MovesByRatingChart';
import { MaiaMoveQualityBar } from '@/components/analysis/MaiaMoveQualityBar';
import { useEngineUnsupportedNotice } from '@/components/analysis/EngineUnsupportedNotice';
import type { HoveredQualityMove } from '@/components/analysis/MaiaMoveQualityBar';
import { Card, CardHeader, CardBody } from '@/components/ui/card';
import { Switch } from '@/components/ui/switch';
import { MAIA_ACCENT } from '@/lib/theme';
import { InfoPopover } from '@/components/ui/info-popover';
import { cn } from '@/lib/utils';
import type { MoveCurvePoint } from '@/hooks/useMaiaEngine';
import type { MoverColor } from '@/lib/liveFlaw';
import { onlyGoodMoveSan } from '@/lib/gemMove';

const MAIA_SOURCE_URL = 'https://github.com/CSSLab/maia3';
const MAIA_SITE_URL = 'https://maiachess.com';

export interface MaiaHumanPanelProps {
  /** Current "you are here" ELO (useMaiaEloDefault's selectedElo). The ELO slider
   *  itself lives outside this card on desktop — it drives both the FlawChess and
   *  Maia engines, so it doesn't belong inside the Maia card. */
  selectedElo: number;
  /** useMaiaEngine's perElo verbatim — [] renders the chart's own waiting placeholder. */
  perElo: MoveCurvePoint[];
  /**
   * useMaiaEngine's isLadderComplete. Passed to
   * `MaiaMoveQualityBar` ONLY — that component freezes its verdict/buckets on
   * this flag; `MovesByRatingChart` stays ungated and paints from whatever
   * `perElo` holds.
   */
  isLadderComplete: boolean;
  playedSan: string | null;
  bestSan: string | null;
  /** Analysis.tsx's selectCandidatesByMass output — the exact candidate set to render. */
  shownSans: string[];
  /** Analysis.tsx's classifyMoveQuality output merged with grading evals, keyed by SAN. */
  qualityBySan: Map<string, MoveQualityEval>;
  /** Side to move at this position (sideToMoveFromFen) — threaded into MaiaMoveQualityBar so its
   *  prose can re-sign white-POV evals to the addressed player's frame. */
  mover: MoverColor;
  /** Primary engine's top PV lines (best + 2nd-best) for the tooltip's engine-reference header. */
  engineTopLines: EngineLine[];
  /** Fired with the move-quality bar's hovered segment moves so the page can draw board arrows. */
  onHoverMovesChange?: (moves: HoveredQualityMove[] | null) => void;
  /** Plays a named prose move (from the move-quality bar's position verdict) as a
   *  free move on the board. */
  onPlayMove?: (san: string) => void;
  /** True when the analysed position is the opponent's move — frames the verdict prose around
   *  the opponent rather than "you". */
  isOpponentToMove?: boolean;
  className?: string;
  /** The Maia switch. Off: the body says so instead of a skeleton that would pulse forever. */
  enabled?: boolean;
  /** The header switch. Omitted, the header has no switch. */
  onToggleEnabled?: (enabled: boolean) => void;
  /**
   * Optional footer below the card body: the Maia tab passes the shared ELO slider.
   * It never scrolls; the body above it does when the card is height-bounded.
   */
  footer?: React.ReactNode;
}

/**
 * Chart height: what the card body leaves after a fixed reserve for the move-quality bar
 * and its verdict (96px measured, plus the 12px gap; `100cqh` is the body's content box, so
 * its padding is already out), between a floor and a ceiling. Measured against the body's height
 * (`100cqh`, the body is a size container), not against what the verdict leaves, so the
 * chart keeps its size from move to move while the verdict's line count changes. Below the
 * floor the body scrolls. Replaces the fixed 192px chart, which alone filled the tab on the
 * foldable's inner screen in portrait (Phase 267 UAT).
 */
const FILL_CHART_HEIGHT_CLASS = 'h-[clamp(7rem,calc(100cqh-7rem),20rem)]';

/** Header info tooltip: what the chart shows + compact Maia attribution. */
function MaiaInfoTooltip(): React.ReactElement {
  return (
    <InfoPopover ariaLabel="About human-move predictions" testId="maia-info-popover">
      <div className="max-w-xs space-y-2">
        <p>
          This chart shows how often real players at each rating actually pick each
          move in this position — the human choice, not the engine's best move. Every
          curve traces one candidate move, so you can see its popularity rise or fall
          as players get stronger, and read off what a player at your level would most
          likely play.
        </p>
        <p>
          When the best move is the only good one, its line changes color with rating:
          violet (gem) where at most 30% of players at that rating would find it, blue
          (great) up to 70%, and green (best) above that.
        </p>
        <p>
          Predictions come from{' '}
          <a
            href={MAIA_SOURCE_URL}
            data-umami-event="outbound-maia-model"
            target="_blank"
            rel="noopener noreferrer"
            data-testid="maia-info-link-maia3"
            className="underline"
          >
            maia3
          </a>
          , a neural network trained on millions of human games. Check out{' '}
          <a
            href={MAIA_SITE_URL}
            data-umami-event="outbound-maia-site"
            target="_blank"
            rel="noopener noreferrer"
            data-testid="maia-info-link-maiachess"
            className="underline"
          >
            maiachess.com
          </a>
          .
        </p>
      </div>
    </InfoPopover>
  );
}

export function MaiaHumanPanel({
  selectedElo,
  perElo,
  isLadderComplete,
  playedSan,
  bestSan,
  shownSans,
  qualityBySan,
  mover,
  engineTopLines,
  onHoverMovesChange,
  isOpponentToMove = false,
  onPlayMove,
  className,
  enabled = true,
  onToggleEnabled,
  footer,
}: MaiaHumanPanelProps): React.ReactElement {
  // On a device that can never start Maia (no WASM SIMD)
  // the chart's skeleton would pulse forever — say why instead.
  const unsupportedNotice = useEngineUnsupportedNotice('maia');
  const offNotice = enabled ? null : (
    <div className="flex h-full items-center px-2 text-sm text-muted-foreground" data-testid="maia-off-notice">
      Maia is off.
    </div>
  );
  return (
    // flex-1: the card fills the tab, so the body has a height for the chart to fill and
    // the ELO slider sits at the tab's foot, as on the FlawChess tab.
    <Card className={cn('flex min-h-0 flex-1 flex-col', className)} data-testid="maia-human-panel">
      {/* Violet header pairs with the violet Maia eval bar. "Human Move Probability"
          fits one line in the foldable-landscape panel; the longer "Maia, Human Move
          Probability" wrapped there (Phase 267 UAT). truncate as a last resort. */}
      <CardHeader size="compact" data-testid="maia-human-header" style={{ color: MAIA_ACCENT }}>
        {onToggleEnabled !== undefined && (
          <Switch
            checked={enabled}
            onCheckedChange={onToggleEnabled}
            aria-label="Toggle Maia"
            data-testid="btn-analysis-maia-toggle"
            style={enabled ? { backgroundColor: MAIA_ACCENT } : undefined}
          />
        )}
        <span className="min-w-0 truncate">Human Move Probability</span>
        <MaiaInfoTooltip />
      </CardHeader>
      {/* Only the body scrolls: the card is a flex column whose footer keeps its height,
          so the slider stays in view when the tab is too short for the chart and verdict
          (foldable landscape and portrait, Phase 267 UAT). The parent must give the card a
          bounded height. `[container-type:size]` makes the body the container that the
          chart's `100cqh` height reads. */}
      <CardBody className="flex min-h-0 flex-1 flex-col gap-3 overflow-y-auto p-3 thin-scrollbar [container-type:size]">
        {unsupportedNotice ?? offNotice ?? (
          <>
            <MovesByRatingChart
              perElo={perElo}
              playedSan={playedSan}
              bestSan={bestSan}
              selectedElo={selectedElo}
              shownSans={shownSans}
              qualityBySan={qualityBySan}
              engineTopLines={engineTopLines}
              tieredSan={onlyGoodMoveSan(qualityBySan, bestSan, mover)}
              heightClass={FILL_CHART_HEIGHT_CLASS}
            />
            {/* Move-quality bar below the chart: the shown
                candidates' Maia mass split by Stockfish-graded severity. */}
            <MaiaMoveQualityBar
              perElo={perElo}
              isLadderComplete={isLadderComplete}
              selectedElo={selectedElo}
              shownSans={shownSans}
              qualityBySan={qualityBySan}
              mover={mover}
              onHoverMovesChange={onHoverMovesChange}
              isOpponentToMove={isOpponentToMove}
              onPlayMove={onPlayMove}
            />
          </>
        )}
      </CardBody>
      {/* The ELO slider. Same padding as the FlawChess card's slider row (owner, Phase 267
          UAT). */}
      {footer !== undefined && (
        <div className="shrink-0 px-2 pb-2" data-testid="maia-human-footer">
          {footer}
        </div>
      )}
    </Card>
  );
}
