import { Cpu } from 'lucide-react';
import { ANALYSIS_PENDING_ICON_CLASS, ANALYSIS_PENDING_TINT_CLASS } from '@/lib/theme';
import { cn } from '@/lib/utils';

interface AnalysisPendingPillProps {
  gameId: number;
  /** true → "Analyzing…" (worker actively running); false → "Pending…" (queued/optimistic). */
  leased: boolean;
}

/**
 * The amber "Pending…"/"Analyzing…" pill shown while a game's eval job is
 * in flight, in the app's "Stockfish is working" look (EvalCoverageHeader). Only the icon pulses:
 * the whole pill, faded to half every second, was easy to overlook (owner, Phase 288). Shared by NoAnalysisState and the analysis board (where the eval
 * chart would go while an unanalyzed game's analysis is pending or leased).
 * Presentational only; callers decide when to show it.
 */
export function AnalysisPendingPill({ gameId, leased }: AnalysisPendingPillProps) {
  const label = leased ? 'Analyzing…' : 'Pending…';
  const ariaLabel = leased
    ? 'Analysis is actively running for this game'
    : 'Analysis is pending for this game';

  return (
    <span
      className={cn(
        'loot-label inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-sm font-bold text-foreground',
        ANALYSIS_PENDING_TINT_CLASS,
      )}
      data-testid={`analyzing-${gameId}`}
      aria-label={ariaLabel}
    >
      <Cpu
        className={cn('h-4 w-4 shrink-0 animate-pulse', ANALYSIS_PENDING_ICON_CLASS)}
        aria-hidden="true"
      />
      {label}
    </span>
  );
}
