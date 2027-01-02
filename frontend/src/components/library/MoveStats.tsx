import { ChevronDown } from 'lucide-react';
import { LcdDigits } from '@/components/board/LcdDigits';
import { MoveQualityIcon } from '@/components/icons/MoveQualityIcon';
import { FacepalmBlunderIcon } from '@/components/icons/SeverityGlyphIcon';
import { InfoPopover } from '@/components/ui/info-popover';
import {
  SIDE_SWATCH_BLACK,
  SIDE_SWATCH_WHITE,
  ACTIVE_FILTER_RING_CLASS,
} from '@/lib/theme';
import { FACEPALM_HIGH_CUTOFF } from '@/lib/facepalm';
import { plyFromFen } from '@/lib/gamePlies';
import {
  MOVE_STAT_CATEGORY_ORDER,
  severityCountsBySide,
  tierCountsBySide,
  type FlawMoveCategory,
  type MoveStatCategory,
  type MoveStatSide,
} from '@/lib/moveStatsCounts';
import { cn } from '@/lib/utils';
import { trackFeature } from '@/lib/analytics';
import type { GameFlawCard } from '@/types/library';

/**
 * MoveStats — shared, presentational two-sided move-classification component,
 * used by LibraryGameCard and AnalysisTagsPanel.
 *
 * Renders (a) a single-line accuracy strip — "Accuracy" label, player
 * accuracy, opponent accuracy — where each cell's background is the LITERAL board
 * color (white bg = white, dark bg = black) — and (b) a fixed 8-row category table (Gem, Great,
 * Best, Good, Inaccuracy, Mistake, Blunder, Facepalm), each row a per-side count
 * cell. ALL 8 rows always render, even when every count is 0. Blunder and
 * Facepalm are disjoint (`flawMoveCategory`): together they make up the Lichess
 * blunder count.
 *
 * Counts derive purely from `game.flaw_markers` / `game.eval_series` via
 * `severityCountsBySide` / `tierCountsBySide` — `game.severity_counts`
 * is never read. Opponent-side positive tiers are included deliberately
 * — this is the one surface that reverses the usual `isUserPly`
 * user-scoping.
 */

/** A single (category × side) cell reference — the cycling/hover dispatch unit. */
export interface MoveStatsCellRef {
  kind: 'category';
  category: MoveStatCategory;
  side: MoveStatSide;
}

/** Mobile compact row: the headline categories, no Good and no Inaccuracy (D-05). */
const COMPACT_CATEGORY_ORDER: readonly MoveStatCategory[] = [
  'gem',
  'great',
  'best',
  'mistake',
  'blunder',
  'facepalm',
] as const;

const CATEGORY_LABELS: Record<MoveStatCategory, string> = {
  gem: 'Gem',
  great: 'Great',
  best: 'Best',
  good: 'Good',
  inaccuracy: 'Inaccuracy',
  mistake: 'Mistake',
  blunder: 'Blunder',
  facepalm: 'Facepalm',
};

const SEVERITY_CATEGORIES: readonly FlawMoveCategory[] = [
  'inaccuracy',
  'mistake',
  'blunder',
  'facepalm',
];

/**
 * Shared 3-column grid template for the accuracy strip and the category
 * table: flexible label column on the left, then one fixed-width column per
 * side, so the table's count columns sit exactly under the strip's accuracy
 * pills. 4rem fits "100%" in a bold text-sm pill with breathing room on
 * both sides; the pill fills the column, so widening the column IS the pill's
 * horizontal padding. Counts stay centered because they share the column and
 * are center-aligned.
 */
const SIDE_ALIGNED_GRID_CLASS = 'grid grid-cols-[1fr_4rem_4rem] gap-x-2 items-center';

/** Category icon size, shared by the full table rows and the mobile compact row. */
const CATEGORY_ICON_CLASS = 'h-5 w-5';

function isSeverityCategory(category: MoveStatCategory): category is FlawMoveCategory {
  return (SEVERITY_CATEGORIES as readonly string[]).includes(category);
}

function sameCellRef(a: MoveStatsCellRef | null | undefined, b: MoveStatsCellRef): boolean {
  return a != null && a.category === b.category && a.side === b.side;
}

/** Default for the optional `outlinedRefs` prop: a stable empty list, so no cell rings. */
const NO_OUTLINED_REFS: readonly MoveStatsCellRef[] = [];

function formatAccuracy(value: number | null): string {
  return value === null ? '—' : `${Math.round(value)}%`;
}

/** Row/chip icon: the "???" badge for Facepalm, the move-quality icon for every other category. */
function MoveStatIcon({ category, className }: { category: MoveStatCategory; className?: string }) {
  if (category === 'facepalm') return <FacepalmBlunderIcon className={className} />;
  return <MoveQualityIcon quality={category} className={className} />;
}

/**
 * One-line definition per category for the accuracy-strip info popover. Gem/Great
 * wording mirrors `BestMovesInfo` (FlawFilterControl.tsx); severity cutoffs are the
 * Lichess-aligned win-chance drops in `app/services/flaws_service.py`.
 */
const CATEGORY_DEFINITIONS: Record<MoveStatCategory, string> = {
  gem: "The engine's clear best move, which fewer than ~3 in 10 rating peers would find.",
  great: "The engine's clear best move, found by roughly 3 in 10 to 7 in 10 rating peers.",
  best: "The engine's top move.",
  good: 'Not the top move, but costs less than 5% winning chances.',
  inaccuracy: 'Costs 5–10% winning chances.',
  mistake: 'Costs 10–15% winning chances.',
  blunder: 'Costs 15% winning chances or more.',
  facepalm: `A blunder that should have been easy to see for a player at the mover's level: a facepalm score of ${FACEPALM_HIGH_CUTOFF}% or more.`,
};

/** Accuracy-strip help popover: explains Accuracy and all eight move qualities. */
function MoveStatsInfo({ gameId }: { gameId?: number }) {
  return (
    <InfoPopover
      ariaLabel="About accuracy and move qualities"
      testId={tid('move-stats-info', gameId)}
      side="bottom"
    >
      <p>
        <strong>Accuracy</strong>: how well each side kept its winning chances, move by
        move. 100% means no move gave anything away.
      </p>
      <ul className="mt-1.5 space-y-1">
        {MOVE_STAT_CATEGORY_ORDER.map((category) => (
          <li key={category} className="flex items-start gap-1.5">
            <MoveStatIcon category={category} className="mt-px h-3.5 w-3.5 shrink-0" />
            <span>
              <strong>{CATEGORY_LABELS[category]}</strong>: {CATEGORY_DEFINITIONS[category]}
            </span>
          </li>
        ))}
      </ul>
      <p className="mt-1.5">
        Gems and Greats combine <strong>Stockfish</strong> (the move is clearly best) with{' '}
        <strong>Maia</strong>, which estimates how many players at the mover&apos;s level
        would find it.
      </p>
      <p className="mt-1.5">
        Accuracy, inaccuracies, mistakes and blunders use the same formulas as{' '}
        <strong>Lichess</strong>, so they match Lichess&apos;s game analysis. Blunders and facepalms together make up
        Lichess&apos;s blunder count.
      </p>
    </InfoPopover>
  );
}

export interface MoveStatsProps {
  game: GameFlawCard;
  /**
   * Optional game id — when provided, every `data-testid` is
   * suffixed `-${gameId}` so multiple `MoveStats` instances rendered
   * simultaneously on the same page (e.g. the Library games list, one card
   * per game) expose distinct, individually-targetable testids for browser
   * automation (CLAUDE.md testid-uniqueness rule). Omitted entirely when not
   * provided — keeps the plain testids the component's own tests assert against.
   */
  gameId?: number;
  /** Fires when a non-zero cell is clicked/activated (keyboard Enter/Space). */
  onCellActivate?: (ref: MoveStatsCellRef) => void;
  /** Fires on pointer/focus enter with the cell ref, and on leave with null. */
  onCellHover?: (ref: MoveStatsCellRef | null) => void;
  /** The cell currently selected for cycling (drives the active-cell style). */
  activeRef?: MoveStatsCellRef | null;
  /**
   * The cells the global flaw filter is emphasizing (library-only): one per selected
   * Flaws tag plus the Gem / Great cells for the has gem / has great tags. A cell is
   * ringed when any ref matches it. Omitted (the /analysis tags panel) rings nothing.
   */
  outlinedRefs?: readonly MoveStatsCellRef[];
  /**
   * Mobile collapsed rendering. The full 8-row two-sided table is hidden
   * (native `hidden` attribute on its charcoal card) rather than unmounted, so
   * the toggle never remounts the component or loses hover/active state.
   * Meaningful only together with `showCompactRow` (the mobile card).
   */
  collapsed?: boolean;
  /**
   * Mobile only: render the single-line, 7-column compact summary
   * row — one `count + icon` cell per headline category (user-side counts) plus a
   * trailing chevron toggle — in place of the full two-sided table. Tapping a
   * cell cycles the eval chart through that category's moves (via
   * `onCellActivate`, scoped to the user's side); the chevron flips the
   * `collapsed` table open/shut via `onToggleCollapse`. Omitted on desktop and
   * /analysis, which always show the full table.
   */
  showCompactRow?: boolean;
  /** Chevron handler for the compact row (mobile expand/collapse). */
  onToggleCollapse?: () => void;
  className?: string;
}

/** Appends `-${gameId}` to a base testid when gameId is provided, else the base unchanged. */
function tid(base: string, gameId?: number): string {
  return gameId != null ? `${base}-${gameId}` : base;
}

export function MoveStats({
  game,
  gameId,
  onCellActivate,
  onCellHover,
  activeRef = null,
  outlinedRefs = NO_OUTLINED_REFS,
  collapsed = false,
  showCompactRow = false,
  onToggleCollapse,
  className,
}: MoveStatsProps) {
  const startPly = plyFromFen(game.initial_fen);
  const severityCounts = severityCountsBySide(game.flaw_markers ?? [], startPly);
  const tierCounts = tierCountsBySide(game.eval_series ?? [], startPly);

  // The user's own board color, scoping the mobile compact row's counts and
  // cycling to the user's moves.
  // Column order is player-first via playerSide/opponentSide,
  // but side identity stays color-absolute — do not conflate the two.
  const userSide: MoveStatSide = game.user_color === 'black' ? 'black' : 'white';

  const playerSide: MoveStatSide = userSide;
  const opponentSide: MoveStatSide = userSide === 'white' ? 'black' : 'white';

  function countFor(category: MoveStatCategory, side: MoveStatSide): number {
    if (isSeverityCategory(category)) return severityCounts[side][category];
    return tierCounts[side][category];
  }

  function isOutlined(ref: MoveStatsCellRef): boolean {
    return outlinedRefs.some((outlined) => sameCellRef(outlined, ref));
  }

  function renderAccuracyCell(side: MoveStatSide) {
    const value = side === 'white' ? game.white_accuracy : game.black_accuracy;
    return (
      <div
        data-testid={tid(`move-stats-accuracy-${side}`, gameId)}
        className={cn(
          'flex items-center justify-center rounded-md py-1.5 text-sm font-bold',
          side === 'white' ? 'side-badge-white' : 'side-badge-black',
        )}
      >
        {/* Color-literal side swatch: a small square filled with the side's
            actual board color, bordered in the opposing tone so it stays
            visible on the same-colored pill background. Replaces the ■/□ text
            glyphs, which inverted their meaning on the white pill (black ink). */}
        <span
          aria-hidden="true"
          className={cn(
            'mr-1.5 inline-block h-2.5 w-2.5 rounded-[2px] border',
            side === 'white' ? 'border-black/60' : 'border-white/40',
          )}
          style={{ backgroundColor: side === 'white' ? SIDE_SWATCH_WHITE : SIDE_SWATCH_BLACK }}
        />
        {value === null ? (
          <span className={side === 'white' ? 'opacity-50' : 'opacity-60'}>—</span>
        ) : (
          <LcdDigits>{formatAccuracy(value)}</LcdDigits>
        )}
      </div>
    );
  }

  function renderCountCell(category: MoveStatCategory, side: MoveStatSide) {
    const count = countFor(category, side);
    const ref: MoveStatsCellRef = { kind: 'category', category, side };
    const testId = tid(`move-stats-cell-${category}-${side}`, gameId);

    if (count === 0) {
      return (
        <div
          data-testid={testId}
          className="py-0.5 text-center text-sm text-muted-foreground"
        >
          0
        </div>
      );
    }

    return (
      <div className="py-0.5 text-center">
        <button
          type="button"
          data-testid={testId}
          aria-label={`${count} ${CATEGORY_LABELS[category]} for ${side}`}
          className={cn(
            'cursor-pointer rounded px-1 text-sm font-bold',
            sameCellRef(activeRef, ref) && 'underline',
            isOutlined(ref) && ACTIVE_FILTER_RING_CLASS,
          )}
          onClick={() => onCellActivate?.(ref)}
          onMouseEnter={() => onCellHover?.(ref)}
          onMouseLeave={() => onCellHover?.(null)}
          onFocus={() => onCellHover?.(ref)}
          onBlur={() => onCellHover?.(null)}
        >
          {count}
        </button>
      </div>
    );
  }

  // Accuracy strip: single row — info popover + "Accuracy" label on the left, then
  // player accuracy, opponent accuracy. Rendered as the charcoal card's header
  // band (CardHeader's bg-card-band + border-b); px-2 matches the table's p-2 so
  // the pill columns line up with the count columns. py-0.5 (not py-1) keeps the
  // card's natural height in line with lib/gameCardGeometry.ts, which derives the
  // Library desktop miniboard size from it, so board and card end level.
  const accuracyStrip = (
    <div
      className={cn(SIDE_ALIGNED_GRID_CLASS, 'bg-card-band border-b border-card-edge px-2 py-0.5')}
      data-testid={tid('move-stats-accuracy-strip', gameId)}
    >
      <h4 className="flex items-center gap-2 py-1.5 text-sm font-semibold">
        {/* Sized like the MoveQualityIcon (h-5 w-5) in the table rows below,
            so the label column reads as one aligned icon+text list. */}
        <span className="flex h-5 w-5 items-center justify-center">
          <MoveStatsInfo gameId={gameId} />
        </span>
        Accuracy
      </h4>
      {renderAccuracyCell(playerSide)}
      {renderAccuracyCell(opponentSide)}
    </div>
  );

  // One charcoal card: accuracy strip as the header band, then the body — the
  // mobile compact row (when requested) and the full two-sided category table.
  // flex-1 lets the card fill a height-constrained caller (the Library desktop
  // card stretches it to the miniboard height); a no-op in auto-height parents.
  return (
    <div data-testid={tid('move-stats', gameId)} className={cn('flex flex-col', className)}>
      <div
        className="charcoal-texture flex flex-1 flex-col overflow-hidden rounded-md"
        data-testid={tid('move-stats-table-card', gameId)}
      >
        {accuracyStrip}

        {/* Mobile compact summary row: 7 columns spanning the card width
            — one `count + icon` cell per headline category (user-side counts)
            plus a trailing chevron toggle; the table below keeps all 8 rows. */}
        {showCompactRow && (
          <div
            className="grid grid-cols-7 items-center gap-1 p-2"
            data-testid={tid('move-stats-compact', gameId)}
          >
            {COMPACT_CATEGORY_ORDER.map((category) => {
              const count = countFor(category, userSide);
              const ref: MoveStatsCellRef = { kind: 'category', category, side: userSide };
              const testId = tid(`move-stats-compact-cell-${category}`, gameId);
              const inner = (
                <>
                  <span className="text-sm font-bold tabular-nums">{count}</span>
                  <MoveStatIcon category={category} className={CATEGORY_ICON_CLASS} />
                </>
              );
              if (count === 0) {
                return (
                  <span
                    key={category}
                    data-testid={testId}
                    className="flex items-center justify-center gap-0.5 text-muted-foreground"
                  >
                    {inner}
                  </span>
                );
              }
              return (
                <button
                  key={category}
                  type="button"
                  data-testid={testId}
                  aria-label={`${count} ${CATEGORY_LABELS[category]} for ${userSide}`}
                  className={cn(
                    'flex cursor-pointer items-center justify-center gap-0.5 rounded',
                    sameCellRef(activeRef, ref) && 'underline',
                    isOutlined(ref) && ACTIVE_FILTER_RING_CLASS,
                  )}
                  onClick={() => onCellActivate?.(ref)}
                  onMouseEnter={() => onCellHover?.(ref)}
                  onMouseLeave={() => onCellHover?.(null)}
                  onFocus={() => onCellHover?.(ref)}
                  onBlur={() => onCellHover?.(null)}
                >
                  {inner}
                </button>
              );
            })}
            <button
              type="button"
              data-testid={tid('move-stats-expand-toggle', gameId)}
              aria-label={collapsed ? 'Expand move stats' : 'Collapse move stats'}
              className="flex items-center justify-center text-muted-foreground hover:text-foreground"
              onClick={() => {
                // Discovery only: track the expand, never the collapse.
                if (collapsed) trackFeature('panel-open', { target: 'move-stats-expand' });
                onToggleCollapse?.();
              }}
            >
              <ChevronDown className={cn('h-5 w-5 transition-transform', !collapsed && 'rotate-180')} />
            </button>
          </div>
        )}

      {/* Full two-sided category table. Hidden via the native
          attribute (not unmounted) so the mobile toggle preserves hover/active
          state; the card and its accuracy header stay visible. Shares the strip's
          grid template so each side's count column sits centered under its
          accuracy pill. Rows use `contents` so all rows participate in the one
          shared grid. */}
        <div
          // pt-0 under the compact row, whose own p-2 already spaces the two.
          className={cn(SIDE_ALIGNED_GRID_CLASS, 'p-2', showCompactRow && 'pt-0')}
          hidden={collapsed}
          data-testid={tid('move-stats-table', gameId)}
        >
          {MOVE_STAT_CATEGORY_ORDER.map((category) => {
            // Rows where neither side has a count are kept but dimmed,
            // so the table reads as only the rows that actually occurred.
            const bothZero =
              countFor(category, 'white') === 0 && countFor(category, 'black') === 0;
            return (
              <div
                key={category}
                className="contents"
                data-testid={tid(`move-stats-row-${category}`, gameId)}
              >
                <div className={cn('flex items-center gap-2 py-0.5', bothZero && 'opacity-40')}>
                  <MoveStatIcon category={category} className={CATEGORY_ICON_CLASS} />
                  <span className="text-sm">{CATEGORY_LABELS[category]}</span>
                </div>
                {renderCountCell(category, playerSide)}
                {renderCountCell(category, opponentSide)}
              </div>
            );
          })}
        </div>
      </div>
    </div>
  );
}
