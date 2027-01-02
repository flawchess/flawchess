import { useMemo } from 'react';
import { Link } from 'react-router';
import { Search, Clock } from 'lucide-react';
import {
  SEV_BLUNDER,
  SEV_MISTAKE,
  SEV_INACCURACY,
} from '@/lib/theme';
import { Card, CardHeader } from '@/components/ui/card';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/tooltip';
import { PlatformIcon } from '@/components/icons/PlatformIcon';
import { LazyMiniBoard } from '@/components/board/LazyMiniBoard';
import { isFacepalmBlunder } from '@/lib/facepalm';
import { ChipPopover } from '@/components/library/ChipPopover';
import {
  ChipDefinition,
  FLAW_CHIP_TRIGGER_CLASS,
  FlawSeverityChip,
  FlawTacticChip,
} from '@/components/library/FlawChips';
import { TagChip } from '@/components/library/TagChip';
import { listPly } from '@/lib/gamePlies';
import { platformPlyUrl } from '@/lib/platformLinks';
import { buildFlawBoard, type FlawBoardInput } from '@/lib/flawBoard';
import { TAG_DEFINITIONS } from '@/lib/tagDefinitions';
import { getTagFamily } from '@/lib/tagVisuals';
import { cn } from '@/lib/utils';
import { formatMoveNotation } from '@/lib/openingInsights';
import { useFlawBoardSize } from '@/hooks/useFlawBoardSize';
import { buildGameAnalysisUrl } from '@/lib/analysisUrl';
import { trackFeature } from '@/lib/analytics';
import type { FlawListItem, FlawSeverity, FlawTag, TacticOrientation } from '@/types/library';

// Standalone component (sibling to LibraryGameCard — does not import from it).

/** Move times below this show one decimal ("8.4s"), longer ones whole seconds ("62s"). */
const MOVE_TIME_DECIMAL_MAX_SECONDS = 10;

// Severity → accent color mapping (the card's left spine)
const SEVERITY_COLOR: Record<FlawSeverity, string> = {
  blunder: SEV_BLUNDER,
  mistake: SEV_MISTAKE,
  inaccuracy: SEV_INACCURACY,
};

// Copied verbatim from LibraryGameCard.tsx — same display requirements; the two
// cards are standalone siblings and share no import.
function formatDate(dateStr: string | null): string {
  if (!dateStr) return '—';
  try {
    return new Date(dateStr).toLocaleDateString(undefined, {
      year: 'numeric',
      month: 'short',
      day: 'numeric',
    });
  } catch {
    return dateStr;
  }
}

/**
 * Format a clock value (seconds) as mm:ss using floor division.
 * Mirrors the EvalChart formatClock local helper (kept local, no shared import).
 * Only called when clockSec is non-null.
 */
function formatClock(clockSec: number): string {
  const totalSec = Math.floor(clockSec);
  const minutes = Math.floor(totalSec / 60);
  const seconds = totalSec % 60;
  return `${minutes}:${seconds.toString().padStart(2, '0')}`;
}

/** Seconds spent on the flawed move. */
function formatMoveTime(seconds: number): string {
  return `${seconds.toFixed(seconds < MOVE_TIME_DECIMAL_MAX_SECONDS ? 1 : 0)}s`;
}

/** Timing and phase tags are context that nearly every flaw has, so they come last. */
function isContextTag(tag: FlawTag): boolean {
  const family = getTagFamily(tag);
  return family === 'tempo' || family === 'phase';
}

/** A tag chip; hover or tap explains it. */
function FlawTagChip({ flaw, tag }: { flaw: FlawListItem; tag: FlawTag }) {
  return (
    <ChipPopover
      testId={`flaw-tag-${tag}-${flaw.game_id}-${flaw.ply}`}
      ariaLabel={`${tag}. ${TAG_DEFINITIONS[tag]}`}
      content={<ChipDefinition term={tag}>{TAG_DEFINITIONS[tag]}</ChipDefinition>}
    >
      <span className={cn('inline-flex rounded-full', FLAW_CHIP_TRIGGER_CLASS)}>
        <TagChip tag={tag} gameId={flaw.game_id} showDefinitionPopover={false} />
      </span>
    </ChipPopover>
  );
}

/** The chips below the details: tactics, opportunity and impact, then timing and phase. */
function FlawTags({ flaw, showMissed, showAllowed }: {
  flaw: FlawListItem;
  showMissed: boolean;
  showAllowed: boolean;
}) {
  const tags = [...flaw.tags].sort((a, b) => Number(isContextTag(a)) - Number(isContextTag(b)));
  if (tags.length === 0 && !showMissed && !showAllowed) return null;
  return (
    <div className="flex min-w-0 flex-wrap items-center gap-x-1.5 gap-y-1" data-testid="flaw-card-tags">
      {showMissed && (
        <FlawTacticChip
          gameId={flaw.game_id}
          testId={`flaw-tactic-missed-${flaw.game_id}-${flaw.ply}`}
          motif={flaw.missed_tactic_motif}
          orientation="missed"
        />
      )}
      {showAllowed && (
        <FlawTacticChip
          gameId={flaw.game_id}
          testId={`flaw-tactic-allowed-${flaw.game_id}-${flaw.ply}`}
          motif={flaw.allowed_tactic_motif}
          orientation="allowed"
        />
      )}
      {tags.map((tag) => (
        <FlawTagChip key={tag} flaw={flaw} tag={tag} />
      ))}
    </div>
  );
}

/** Platform icon, linked to the exact ply on the platform when there is a URL. */
function FlawPlatformLink({ flaw }: { flaw: FlawListItem }) {
  const url = platformPlyUrl(flaw.platform, flaw.platform_url, listPly(flaw, flaw.ply), flaw.user_color);
  const icon = <PlatformIcon platform={flaw.platform} className="h-4 w-4" />;
  if (!url) return <span className="text-muted-foreground">{icon}</span>;
  return (
    <Tooltip content="Open at this move on platform">
      <a
        href={url}
        data-umami-event="outbound-platform-flaw"
        data-umami-event-platform={flaw.platform}
        target="_blank"
        rel="noopener noreferrer"
        // Padding with a matching negative margin: a larger tap target, same layout.
        className="-m-2 p-2 text-brand-brown-light transition-colors hover:text-brand-brown-highlight"
        aria-label="Open at this move on platform"
        data-testid={`flaw-card-platform-link-${flaw.game_id}-${flaw.ply}`}
      >
        {icon}
      </a>
    </Tooltip>
  );
}

/** The one-line rows beside the board: clock, opponent, date. */
function FlawDetails({ flaw }: { flaw: FlawListItem }) {
  // Opponent: the side the user is NOT playing.
  const isWhite = flaw.user_color === 'white';
  const opponentName = (isWhite ? flaw.black_username : flaw.white_username) ?? '?';
  const opponentRating = isWhite ? flaw.black_rating : flaw.white_rating;
  const clockText = [
    flaw.clock_seconds != null ? formatClock(flaw.clock_seconds) : null,
    flaw.move_seconds != null ? formatMoveTime(flaw.move_seconds) : null,
  ]
    .filter((part) => part != null)
    .join(' · ');
  return (
    <div className="flex min-w-0 flex-col gap-0.5 text-sm text-muted-foreground">
      {clockText !== '' && (
        <span className="flex min-w-0 items-center gap-1">
          <Clock className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
          <span className="truncate">{clockText}</span>
        </span>
      )}
      {/* A long name is cut off, the rating stays. */}
      <Tooltip content={opponentName}>
        <span className="flex min-w-0 gap-1">
          <span className="truncate">vs {opponentName}</span>
          {opponentRating !== null && <span className="shrink-0">({opponentRating})</span>}
        </span>
      </Tooltip>
      {flaw.played_at && <span className="truncate">{formatDate(flaw.played_at)}</span>}
    </div>
  );
}

/** The card's board input (see `buildFlawBoard` in lib/flawBoard). */
function flawBoardInput(flaw: FlawListItem): FlawBoardInput {
  return {
    fenBefore: flaw.fen,
    fenAfter: flaw.fen_after,
    moveUci: flaw.move_uci,
    bestMove: flaw.best_move,
    replyMove: flaw.reply_move,
    severity: flaw.severity,
    facepalm: flaw.severity === 'blunder' && isFacepalmBlunder(flaw.facepalm_score),
    missedTacticMotif: flaw.missed_tactic_motif,
    missedTacticDepth: flaw.missed_tactic_depth,
    allowedTacticMotif: flaw.allowed_tactic_motif,
    allowedTacticDepth: flaw.allowed_tactic_depth,
  };
}

/**
 * Props for FlawCard.
 *
 * tacticOrientation controls which chip(s) render.
 * Default 'either' = show both when both exist (backward-compatible).
 */
export interface FlawCardProps {
  flaw: FlawListItem;
  /** Orientation filter — controls which tactic chip(s) render. */
  tacticOrientation?: TacticOrientation;
}

/**
 * FlawCard — one flawed-move card for the Flaws subtab grid. One layout at every width:
 *
 *   header:  severity chip (the facepalm popover trigger on a scored blunder), move, platform link
 *   body:    miniboard of the position after the flaw (buildFlawBoard, lib/flawBoard) | details and
 *            tags; each tag explains itself on hover or tap
 *   footer:  full-width Analyze button
 *
 * Security: user-provided strings (usernames, platform_url) are React children
 * or href (auto-escaped). platform link uses target=_blank + rel=noopener
 * noreferrer (reverse-tabnabbing guard).
 */
export function FlawCard({ flaw, tacticOrientation = 'either' }: FlawCardProps) {
  const { ref: contentRef, boardSize } = useFlawBoardSize();

  const flipped = flaw.user_color === 'black';
  const severityColor = SEVERITY_COLOR[flaw.severity];

  // Never null here: a Flaw card always has its board before the move to fall back to.
  const board = useMemo(
    () => buildFlawBoard(flawBoardInput(flaw)) ?? { fen: flaw.fen, arrows: undefined },
    [flaw],
  );
  // The same orientation + motif condition decides whether each tactic chip renders.
  const showAllowedTactic = tacticOrientation !== 'missed' && flaw.allowed_tactic_motif != null;
  const showMissedTactic = tacticOrientation !== 'allowed' && flaw.missed_tactic_motif != null;

  // Move notation — shared primitive, no local helper.
  const moveNotation = flaw.move_san
    ? formatMoveNotation(flaw.ply, flaw.move_san)
    : `Ply ${flaw.ply}`;

  return (
    <Card
      as="article"
      accentColor={severityColor}
      overflowVisible
      data-testid={`flaw-card-${flaw.game_id}-${flaw.ply}`}
    >
      {/* rounded-t-md because overflowVisible turns the card's own corner clip off. */}
      <CardHeader as="h4" size="compact" className="rounded-t-md px-3 py-1.5">
        <FlawSeverityChip
          severity={flaw.severity}
          gameId={flaw.game_id}
          // Numeric-only after the prefix, so the Umami target stays `facepalm-badge`.
          testId={`facepalm-badge-${flaw.game_id}-${flaw.ply}`}
          facepalmScore={flaw.facepalm_score}
          facepalmType={flaw.facepalm_type}
          typeLine={flaw.type_line ?? null}
        />
        <span className="keep-case min-w-0 truncate text-foreground">{moveNotation}</span>
        <span className="ml-auto flex shrink-0 items-center">
          <FlawPlatformLink flaw={flaw} />
        </span>
      </CardHeader>

      <div className="p-3">
        <div ref={contentRef} className="flex flex-col gap-2.5">
          <div className="flex gap-3">
            <LazyMiniBoard
              fen={board.fen}
              flipped={flipped}
              size={boardSize}
              arrows={board.arrows}
              squareMarkers={board.squareMarkers}
              lastMove={board.lastMove}
              lastMoveColor={board.lastMoveColor}
            />
            <div className="flex min-w-0 flex-1 flex-col gap-2">
              <FlawDetails flaw={flaw} />
              <FlawTags flaw={flaw} showMissed={showMissedTactic} showAllowed={showAllowedTactic} />
            </div>
          </div>
          <Button asChild variant="brand-outline" className="w-full">
            {/* Real <a> via Link for middle-click / cmd-click new-tab support. */}
            <Link
              to={buildGameAnalysisUrl(flaw.game_id, flaw.ply)}
              data-testid="btn-flaw-analyze"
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
    </Card>
  );
}
