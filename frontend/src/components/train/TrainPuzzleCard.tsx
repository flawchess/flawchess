import { useMemo, type ReactElement } from 'react';
import { Link } from 'react-router';
import { format, parseISO } from 'date-fns';
import { CircleCheck, Search } from 'lucide-react';
import { Card } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { LazyMiniBoard } from '@/components/board/LazyMiniBoard';
import { MoveQualityIcon } from '@/components/icons/MoveQualityIcon';
import { FacepalmBlunderIcon } from '@/components/icons/SeverityGlyphIcon';
import { FacepalmBadgePopover } from '@/components/library/FacepalmBadgePopover';
import {
  FLAW_CHIP_TRIGGER_CLASS,
  FlawSeverityChip,
  FlawTacticChip,
} from '@/components/library/FlawChips';
import { useBelowSm, useMiniBoardSize } from '@/hooks/useMiniBoardSize';
import { buildFlawBoard } from '@/lib/flawBoard';
import { buildGameAnalysisUrl } from '@/lib/analysisUrl';
import { isFacepalmBlunder } from '@/lib/facepalm';
import { TACTIC_FAMILY_FOR_MOTIF } from '@/lib/tacticComparisonMeta';
import { trackFeature } from '@/lib/analytics';
import { formatTimeControl } from '@/lib/formatTimeControl';
import { formatMoveNotation } from '@/lib/openingInsights';
import { cn } from '@/lib/utils';
import {
  FLAWCHESS_ENGINE_ACCENT,
  FLAW_FIXED_GLOW_SOFT,
  SEV_BLUNDER,
  SEV_MISTAKE,
} from '@/lib/theme';
import type { ArchiveList, ArchiveSeverity, TrainArchiveItem } from '@/types/train';
import { Tooltip } from '@/components/ui/tooltip';

/**
 * One archived (mastered or parked) Train puzzle.
 *
 * The board is the Flaw card's (`buildFlawBoard`, Phase 279): the position after the
 * mistake the user played, the move as a severity tint with its badge, a green arrow
 * for the move that should have been played and a blue arrow for the opponent's
 * reply, each with its tactic depth. Archived puzzles never come back to be solved
 * (the Retry of SEED-261106-q92 was dropped), so the answer is no secret here. The
 * text column names the move, its severity ("???" on a facepalm blunder, with the
 * facepalm popover) and the tactic chips, with the Flaw card's shared chips (FlawChips).
 *
 * A mastered card takes the bronze "Flaw fixed" look of `TrainFlawFixedBanner`,
 * with a softer halo because a whole grid of them is on screen at once. Its heading
 * spans the card above the board, and the played mistake shrinks to a move-quality
 * icon, keeping its severity color: it is the flaw the user fixed.
 *
 * One horizontal tree at every width (D-05): `useMiniBoardSize` already
 * resolves the right board size above and below the `sm` breakpoint.
 */

const DESKTOP_BOARD_SIZE = 200;
// D-07's date format. Both the game date and the mastered/parked date use it.
const ARCHIVE_DATE_FORMAT = 'MMM d, yyyy';

const SEVERITY_COLOR: Record<ArchiveSeverity, string> = {
  blunder: SEV_BLUNDER,
  mistake: SEV_MISTAKE,
};

const PARKED_LABEL = 'Parked';

// Grid placement per list. A mastered card stacks its heading above the board and the
// details at every width, so auto-placement is enough. A parked card's played move sits on
// its own row above the board below sm, where the narrow text column has no height to spare
// for the badge (it would push Analyze below the board), and beside the board from sm.
const CARD_LAYOUT: Record<ArchiveList, { grid: string; board: string; details: string }> = {
  mastered: { grid: '', board: '', details: '' },
  parked: {
    grid: 'sm:grid-rows-[auto_1fr] sm:gap-y-0',
    board: 'sm:col-start-1 sm:row-span-2 sm:row-start-1',
    details: 'sm:col-start-2 sm:row-start-2',
  },
};

function capitalize(word: string): string {
  return word.charAt(0).toUpperCase() + word.slice(1);
}

function formatArchiveDate(isoDate: string): string {
  return format(parseISO(isoDate), ARCHIVE_DATE_FORMAT);
}

/** `Parked Oct 3, 2026`. A null date drops the date part. */
function parkedLine(lastSolvedAt: string | null): string {
  if (lastSolvedAt === null) return PARKED_LABEL;
  return `${PARKED_LABEL} ${formatArchiveDate(lastSolvedAt)}`;
}

/** The mastered card's heading: "Flaw fixed" and the date it was mastered. */
function FlawFixedHeading({ masteredAt }: { masteredAt: string | null }): ReactElement {
  return (
    <div className="col-span-2 flex flex-wrap items-center gap-x-2">
      <p
        className="flex items-center gap-1.5 text-lg font-semibold"
        style={{ color: FLAWCHESS_ENGINE_ACCENT }}
        data-testid="train-puzzle-flaw-fixed"
      >
        <CircleCheck className="h-5 w-5 shrink-0" aria-hidden="true" />
        Flaw fixed
      </p>
      {masteredAt !== null && (
        <p className="text-sm text-muted-foreground" data-testid="train-puzzle-status">
          {formatArchiveDate(masteredAt)}
        </p>
      )}
    </div>
  );
}

/** True when the item is a blunder with a facepalm score at or above the cut ("???"). */
function isFacepalmItem(item: TrainArchiveItem): boolean {
  return item.severity === 'blunder' && isFacepalmBlunder(item.facepalm_score);
}

/**
 * The quality icon of the played mistake on a mastered card: "???" on a facepalm blunder. A
 * scored blunder's icon opens the Flaw card's facepalm popover; any other icon has a tooltip.
 */
function MasteredSeverityIcon({
  item,
  severity,
}: {
  item: TrainArchiveItem;
  severity: ArchiveSeverity;
}): ReactElement {
  const facepalm = isFacepalmItem(item);
  const icon = facepalm ? (
    <FacepalmBlunderIcon className="h-5 w-5" />
  ) : (
    <MoveQualityIcon quality={severity} className="h-5 w-5" />
  );
  const score = item.facepalm_score;
  if (severity === 'blunder' && score !== null && item.facepalm_type !== null) {
    return (
      <FacepalmBadgePopover
        testId={`train-puzzle-facepalm-badge-${item.game_id}-${item.ply}`}
        score={score}
        typeLine={item.type_line}
      >
        <span
          className={cn('inline-flex rounded-full', FLAW_CHIP_TRIGGER_CLASS)}
          data-testid="train-puzzle-severity-icon"
        >
          {icon}
        </span>
      </FacepalmBadgePopover>
    );
  }
  const label = facepalm ? 'Facepalm blunder' : capitalize(severity);
  return (
    // The icon itself is aria-hidden, so the wrapper names the severity.
    <Tooltip content={label}>
      <span role="img" aria-label={label} data-testid="train-puzzle-severity-icon">
        {icon}
      </span>
    </Tooltip>
  );
}

/** The played mistake on a mastered card: the move and its quality icon, no tag. */
function MasteredMoveLine({
  item,
  san,
  severity,
}: {
  item: TrainArchiveItem;
  san: string;
  severity: ArchiveSeverity;
}): ReactElement {
  return (
    <div className="flex flex-wrap items-center gap-x-1.5 text-sm">
      <span className="font-medium text-foreground" data-testid="train-puzzle-played-move">
        {formatMoveNotation(item.ply, san)}
      </span>
      <MasteredSeverityIcon item={item} severity={severity} />
    </div>
  );
}

/** A tactic slot that draws a chip: a family-less motif (FlawTacticChip renders nothing) does not. */
function hasTacticChip(motif: string | null): boolean {
  return motif !== null && TACTIC_FAMILY_FOR_MOTIF[motif] != null;
}

/**
 * The Flaw card's tactic chips, missed first; null when no slot draws a chip, so an empty row
 * never adds a gap.
 */
function ArchiveTacticChips({
  item,
  className,
}: {
  item: TrainArchiveItem;
  className?: string;
}): ReactElement | null {
  if (!hasTacticChip(item.missed_tactic_motif) && !hasTacticChip(item.allowed_tactic_motif)) {
    return null;
  }
  return (
    <div
      className={cn('flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1', className)}
      data-testid="train-puzzle-tactics"
    >
      <FlawTacticChip
        gameId={item.game_id}
        testId={`train-puzzle-tactic-missed-${item.game_id}-${item.ply}`}
        motif={item.missed_tactic_motif}
        orientation="missed"
      />
      <FlawTacticChip
        gameId={item.game_id}
        testId={`train-puzzle-tactic-allowed-${item.game_id}-${item.ply}`}
        motif={item.allowed_tactic_motif}
        orientation="allowed"
      />
    </div>
  );
}

/** Opponent name and rating: the side the user is NOT playing. Null name is `?`. */
function opponentLabel(item: TrainArchiveItem): { name: string; rating: number | null } {
  const userIsWhite = item.user_color === 'white';
  return {
    name: (userIsWhite ? item.black_username : item.white_username) ?? '?',
    rating: userIsWhite ? item.black_rating : item.white_rating,
  };
}

export function TrainPuzzleCard({
  item,
  list,
}: {
  item: TrainArchiveItem;
  list: ArchiveList;
}): ReactElement {
  // Capped because the hook returns an uncapped 50vw below sm: the board reached 320px
  // at a 639px viewport, then snapped back to 200px at 640px.
  const boardSize = Math.min(useMiniBoardSize(DESKTOP_BOARD_SIZE), DESKTOP_BOARD_SIZE);
  // Below sm the text column beside the board has no height to spare (see its gap comment):
  // the tactic chips take their own full-width row under the board there, so Analyze stays
  // level with the board. From sm they sit in the column above Analyze.
  const chipsBelowBoard = useBelowSm();
  const opponent = opponentLabel(item);
  // An evicted puzzle (null severity) is no longer classified as a mistake, so its
  // played move is not called out.
  const severityColor = item.severity !== null ? SEVERITY_COLOR[item.severity] : undefined;
  const board = useMemo(
    () =>
      buildFlawBoard({
        // The API sends no board before the move: without the board after it (an
        // unreplayable PGN, or one that ends at this ply) the card shows the empty slot.
        fenBefore: null,
        fenAfter: item.fen_after,
        moveUci: item.played_move_uci,
        bestMove: item.best_move,
        replyMove: item.reply_move,
        severity: item.severity,
        facepalm: isFacepalmItem(item),
        missedTacticMotif: item.missed_tactic_motif,
        missedTacticDepth: item.missed_tactic_depth,
        allowedTacticMotif: item.allowed_tactic_motif,
        allowedTacticDepth: item.allowed_tactic_depth,
      }),
    [item],
  );
  const isMastered = list === 'mastered';
  const layout = CARD_LAYOUT[list];

  return (
    <Card
      as="article"
      accentColor={isMastered ? undefined : severityColor}
      className={isMastered ? FLAW_FIXED_GLOW_SOFT : undefined}
      overflowVisible
      data-testid={`train-puzzle-card-${item.game_id}-${item.ply}`}
    >
      <div className={cn('grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-2 p-3', layout.grid)}>
        {isMastered && <FlawFixedHeading masteredAt={item.last_solved_at} />}
        {!isMastered && item.severity !== null && item.played_move_san !== null && (
          <div className="col-span-2 flex flex-wrap items-center gap-x-2 gap-y-1 text-sm sm:col-span-1 sm:col-start-2 sm:row-start-1 sm:mb-2">
            <span className="font-medium text-foreground" data-testid="train-puzzle-played-move">
              {formatMoveNotation(item.ply, item.played_move_san)}
            </span>
            {/* The Library's severity filter does not apply here, so no active ring. */}
            <FlawSeverityChip
              severity={item.severity}
              gameId={item.game_id}
              testId={`train-puzzle-facepalm-badge-${item.game_id}-${item.ply}`}
              facepalmScore={item.facepalm_score}
              facepalmType={item.facepalm_type}
              typeLine={item.type_line}
              showActiveFilterRing={false}
            />
          </div>
        )}
        <div className={layout.board}>
          {board === null ? (
            // Unreplayable PGN: keep the row (list equals count) with an empty board slot.
            <div
              className="bg-muted rounded shrink-0"
              style={{ width: boardSize, height: boardSize }}
              aria-hidden="true"
              data-testid="train-puzzle-board-unavailable"
            />
          ) : (
            <LazyMiniBoard
              fen={board.fen}
              flipped={item.user_color === 'black'}
              size={boardSize}
              arrows={board.arrows}
              squareMarkers={board.squareMarkers}
              lastMove={board.lastMove}
              lastMoveColor={board.lastMoveColor}
            />
          )}
        </div>
        {/* Tighter gaps below sm: index.css bumps text-sm to 16/24 there, which made this
            column taller than the board on phones under ~392px and pushed Analyze below it. */}
        <div className={cn('flex min-w-0 flex-col gap-1 self-stretch sm:gap-2', layout.details)}>
          {isMastered && item.severity !== null && item.played_move_san !== null && (
            <MasteredMoveLine item={item} san={item.played_move_san} severity={item.severity} />
          )}
          {/* Game details and status (D-07). Usernames are React text children only. */}
          <div className="flex flex-col text-sm text-muted-foreground sm:gap-1">
            {/* break-words: a long unbroken username would otherwise spill out of the
                narrow text column, since the card sets overflowVisible. */}
            <span className="break-words" data-testid="train-puzzle-opponent">
              <span className="text-foreground">{opponent.name}</span>
              {opponent.rating !== null ? ` (${opponent.rating})` : ''}
            </span>
            {item.played_at !== null && (
              <span data-testid="train-puzzle-date">{formatArchiveDate(item.played_at)}</span>
            )}
            {item.time_control_bucket !== null && (
              <span data-testid="train-puzzle-time-control">
                {capitalize(item.time_control_bucket)}
                {item.time_control_str ? ` ${formatTimeControl(item.time_control_str)}` : ''}
              </span>
            )}
            {!isMastered && (
              <span data-testid="train-puzzle-status">{parkedLine(item.last_solved_at)}</span>
            )}
          </div>
          {!chipsBelowBoard && <ArchiveTacticChips item={item} />}
          {/* Action row. mt-auto bottom-aligns it with the board. */}
          <div className="mt-auto flex gap-2">
            <Button asChild variant="brand-outline" className="flex-1">
              {/* Real <a> via Link for middle-click / cmd-click new-tab support. */}
              <Link
                // The position the board shows, after the mistake (Phase 279 D-11), as on
                // the Flaw card; the solve screen's link keeps the puzzle's own position.
                to={buildGameAnalysisUrl(item.game_id, item.ply)}
                data-testid="btn-train-puzzle-analyze"
                aria-label="Analyze game"
                // Internal Link: track in onClick, never data-umami-event (frontend/CLAUDE.md).
                onClick={() => trackFeature('action', { target: 'analyze' })}
              >
                <Search className="h-4 w-4 mr-1" />
                Analyze
              </Link>
            </Button>
          </div>
        </div>
        {chipsBelowBoard && <ArchiveTacticChips item={item} className="col-span-2" />}
      </div>
    </Card>
  );
}
