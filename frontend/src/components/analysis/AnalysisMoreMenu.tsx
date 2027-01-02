import { useState } from 'react';
import type { ReactElement } from 'react';
import { ArrowLeft, Bot, EllipsisVertical, MessageSquare, Settings } from 'lucide-react';
import { useNavigate } from 'react-router';
import { PgnFenMenuItems, type PgnFenMenuItemsProps } from '@/components/analysis/AnalysisTabs';
import {
  BOARD_CONTROL_ICONS,
  LABELLED_BUTTON_CLASS,
  TILE_BUTTON_CLASS,
  TILE_BUTTON_VARIANT,
  TILE_ICON_CLASS,
  TILE_ICON_STROKE,
} from '@/components/board/BoardControls';
import { FeedbackModal } from '@/components/feedback/FeedbackModal';
import { PlatformIcon } from '@/components/icons/PlatformIcon';
import { SettingsSheet } from '@/components/settings/SettingsSheetButton';
import { Button } from '@/components/ui/button';
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu';
import { useTrackedOpen } from '@/hooks/useTrackedOpen';
import { trackFeature } from '@/lib/analytics';
import { cn } from '@/lib/utils';

/** Where Leave goes when the analysis page is the first in-app history entry. */
const LEAVE_FALLBACK_PATH = '/library';

/**
 * Whether the router has an earlier in-app entry. React Router stores its entry index
 * in `history.state.idx`. `history.length` would also count pages of other sites, and
 * `location.key` changes when the first entry is replaced.
 */
function hasInAppHistory(): boolean {
  const state: unknown = window.history.state;
  if (typeof state !== 'object' || state === null || !('idx' in state)) return false;
  return typeof state.idx === 'number' && state.idx > 0;
}

/** The originating platform of the loaded game and the deep link to the shown position there. */
export type AnalysisPlatformLink = { platform: string; url: string };

export type AnalysisMoreMenuProps = PgnFenMenuItemsProps & {
  onFlip: () => void;
  /**
   * "Open on chess.com / lichess": the game on its platform at the shown position (on a
   * sideline, at the main-line position it branches from). Null or absent hides the item:
   * free play, a pasted game, a FlawChess bot game.
   */
  platformLink?: AnalysisPlatformLink | null;
  /** "Play from here": the bot roster with the shown position. Null disables the item: the game
   * is over there, or the engine cannot play the position. */
  playFromHereUrl: string | null;
  /**
   * Trigger shape. 'labelled' (default): the phone/tablet footer's icon-over-label column.
   * 'tile': an icon-only tile matching the desktop controls bar (`size="tile"`), where the
   * menu stands in for the flip button and the move-list header's old PGN/FEN dropdown.
   */
  trigger?: 'labelled' | 'tile';
};

/**
 * The last column of the board controls on /analysis, in every layout. On the phone footer it
 * stands in for the page header (exit, settings, feedback), which phones drop to give the tab
 * panel its height. From lg (the 'tile' trigger) the header is back, so Settings and Feedback
 * drop out (the header holds both); Leave stays. It also holds the PGN/FEN tools and
 * board flip, and "Play from here" (Phase 293). Feedback is here because the page hides the bottom
 * bar, so the More drawer's Feedback item is out of reach (Phase 267 UAT). Opens upward, so the last item is nearest the thumb;
 * Leave sits at the far end, behind a separator.
 */
const FlipIcon = BOARD_CONTROL_ICONS.flip;

export function AnalysisMoreMenu({
  onFlip,
  platformLink = null,
  playFromHereUrl,
  trigger = 'labelled',
  ...pgnFenProps
}: AnalysisMoreMenuProps): ReactElement {
  const navigate = useNavigate();
  const [open, setOpen] = useTrackedOpen(() => trackFeature('panel-open', { target: 'analysis-more' }));
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [feedbackOpen, setFeedbackOpen] = useState(false);

  const leave = (): void => {
    if (hasInAppHistory()) void navigate(-1);
    else void navigate(LEAVE_FALLBACK_PATH, { replace: true });
  };
  const openSettings = (): void => {
    setSettingsOpen(true);
    // Opens SettingsSheet directly, not through SettingsSheetButton.
    trackFeature('panel-open', { target: 'settings' });
  };
  const openFeedback = (): void => {
    setFeedbackOpen(true);
    trackFeature('panel-open', { target: 'feedback' });
  };
  const playFromHere = (): void => {
    if (playFromHereUrl === null) return;
    trackFeature('action', { target: 'play-from-here' });
    void navigate(playFromHereUrl);
  };
  const flip = (): void => {
    onFlip();
    trackFeature('board-tool', { target: 'flip' });
  };

  return (
    <>
      <DropdownMenu open={open} onOpenChange={setOpen}>
        <DropdownMenuTrigger asChild>
          {trigger === 'tile' ? (
            <Button
              variant={TILE_BUTTON_VARIANT}
              size="icon"
              className={TILE_BUTTON_CLASS}
              aria-label="More analysis options"
              data-testid="analysis-btn-more"
            >
              <EllipsisVertical className={TILE_ICON_CLASS} strokeWidth={TILE_ICON_STROKE} aria-hidden="true" />
            </Button>
          ) : (
            <Button
              variant="ghost"
              className={cn(LABELLED_BUTTON_CLASS, 'hover:bg-accent')}
              aria-label="More analysis options"
              data-testid="analysis-btn-more"
            >
              <EllipsisVertical className="h-5 w-5" aria-hidden="true" />
              <span className="text-sm">More</span>
            </Button>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent side="top" align="end" data-testid="analysis-more-menu">
          <DropdownMenuItem data-testid="analysis-menu-leave" onSelect={leave}>
            <ArrowLeft aria-hidden="true" />
            Leave analysis
          </DropdownMenuItem>
          <DropdownMenuSeparator />
          <DropdownMenuItem
            data-testid="analysis-menu-play-from-here"
            disabled={playFromHereUrl === null}
            onSelect={playFromHere}
          >
            <Bot aria-hidden="true" />
            Play from here
          </DropdownMenuItem>
          <PgnFenMenuItems {...pgnFenProps} />
          {/* A real link (new tab), so no onSelect: Umami binds the outbound event to the anchor. */}
          {platformLink != null && (
            <DropdownMenuItem asChild>
              <a
                href={platformLink.url}
                target="_blank"
                rel="noopener noreferrer"
                data-umami-event="outbound-platform-game"
                data-umami-event-platform={platformLink.platform}
                data-testid="analysis-menu-open-on-platform"
              >
                {/* The icon's own aria-label would repeat the platform name in the item's name. */}
                <span aria-hidden="true" className="contents">
                  <PlatformIcon platform={platformLink.platform} />
                </span>
                Open on {platformLink.platform}
              </a>
            </DropdownMenuItem>
          )}
          {/* Phones/tablets only: from lg the header holds Settings and Feedback. */}
          {trigger === 'labelled' && (
            <>
              <DropdownMenuItem data-testid="analysis-menu-settings" onSelect={openSettings}>
                <Settings aria-hidden="true" />
                Settings
              </DropdownMenuItem>
              <DropdownMenuItem data-testid="analysis-menu-feedback" onSelect={openFeedback}>
                <MessageSquare aria-hidden="true" />
                Feedback
              </DropdownMenuItem>
            </>
          )}
          <DropdownMenuItem data-testid="analysis-menu-flip" onSelect={flip}>
            <FlipIcon aria-hidden="true" />
            Flip board
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {trigger === 'labelled' && <SettingsSheet open={settingsOpen} onOpenChange={setSettingsOpen} />}
      {trigger === 'labelled' && <FeedbackModal open={feedbackOpen} onOpenChange={setFeedbackOpen} />}
    </>
  );
}
