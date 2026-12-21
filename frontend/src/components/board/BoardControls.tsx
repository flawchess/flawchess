import type { ReactElement, ReactNode } from 'react';
import { ChevronFirst, ChevronLeft, ChevronRight, ChevronsRight, Repeat2 } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Tooltip } from '@/components/ui/tooltip';
import { cn } from '@/lib/utils';
import { trackFeature } from '@/lib/analytics';

type BoardControlsSize = 'sm' | 'wide' | 'md' | 'lg' | 'tile';

interface BoardControlsProps {
  onBack: () => void;
  onForward: () => void;
  onReset: () => void;
  /** Flip handler. The button renders ONLY when this is supplied: the Train
   * solution screens supply it in the desktop controls row and omit it on phones
   * and tablets (there the board always faces the user's side). */
  onFlip?: () => void;
  canGoBack: boolean;
  /** Enable state for the Reset button. Defaults to `canGoBack` when omitted. */
  canReset?: boolean;
  canGoForward: boolean;
  /**
   * Fast-forward handler. The button renders ONLY when this is supplied —
   * Openings, Bots, Train and the App.tsx mobile board bar all render
   * BoardControls without it and deliberately keep four buttons.
   */
  onFastForward?: () => void;
  /** Enable state for the fast-forward button. Ignored when onFastForward is omitted. */
  canFastForward?: boolean;
  /** Optional slot rendered at the end of the bar: an info icon, or a labelled column
   * (Train's Analyze, the phone /analysis footer's More menu). */
  infoSlot?: React.ReactNode;
  /** Render buttons in a vertical column (used on mobile beside the board) */
  vertical?: boolean;
  /**
   * Flat surface: drop the rounded charcoal pill so the buttons
   * sit directly on the parent bar, reading like the main nav buttons. Used by the
   * mobile /analysis board-controls footer; desktop/Openings keep the pill.
   */
  flat?: boolean;
  /**
   * Render a visible text label under each icon, the icon-over-label column
   * shape `BotGameMobileBar` and the main nav already use. Opt-in, and only
   * meaningful together with `flat` — used by the mobile /analysis footer and
   * the Train reveal phone bar; every desktop/vertical caller stays icon-only
   * with its tooltip.
   */
  labels?: boolean;
  /**
   * Visible label of the forward control in `labels` mode. The Train reveal's
   * phone bar passes "Fwd" because its own Next (next puzzle) button sits
   * right beside it, and two "Next" labels read as the same action.
   */
  forwardLabel?: string;
  /** Button size. 'sm' = h-8 w-8 (desktop), 'wide' = h-8 w-16 (horizontal bar under the board), 'md' = h-9 w-9 (mobile slim row), 'lg' = h-11 w-11 (mobile vertical column), 'tile' = separate 48px tiles with a resting fill and large heavy chevrons (the /analysis desktop panel, the opening explorer, bot play on desktop). Defaults to 'lg' when vertical, 'sm' otherwise. */
  size?: BoardControlsSize;
  /** Explicit Tailwind size classes for the buttons. Overrides `size` when provided — use when width and height need to be decoupled (e.g. `h-9 w-11`). */
  buttonClassName?: string;
  /** Additional CSS classes for the root container */
  className?: string;
  /** Extra classes for the Back and Forward buttons only (the Train reveal tour's
   * stepping-step glow). */
  stepButtonClassName?: string;
}

const SIZE_CLASSES: Record<BoardControlsSize, string> = {
  sm: 'h-8 w-8',
  // The 'sm' height, double width: easier-to-hit ghost buttons in a horizontal bar
  // under the board (Analysis desktop/mid, Openings desktop/mobile).
  wide: 'h-8 w-16',
  md: 'h-9 w-9',
  lg: 'h-11 w-11',
  tile: '',
};

/**
 * One 'tile' button's size: an equal share of the bar at a 48px height. Its look (resting fill,
 * brighter hover) is the Button `board-tile` variant (TILE_BUTTON_VARIANT). Both are exported for
 * a caller's own column in the bar (the /analysis More menu trigger).
 */
export const TILE_BUTTON_CLASS = 'h-12 flex-1';
export const TILE_BUTTON_VARIANT = 'board-tile';
/** Tile icon size and stroke: large, heavy chevrons. Exported with TILE_BUTTON_CLASS. */
export const TILE_ICON_CLASS = 'size-6.5';
export const TILE_ICON_STROKE = 2.75;
/** Default lucide stroke width, used by every non-tile bar. */
const DEFAULT_ICON_STROKE = 2;

type BoardControlIcon = 'reset' | 'back' | 'forward' | 'fastForward' | 'flip';

/**
 * The bar's glyphs, one chevron family (|‹ ‹ › ») plus Repeat2 for flip. Exported so
 * copy that names a control by its icon (the Train reveal tour, Settings, the More menus'
 * Flip item) draws exactly what the bar shows.
 */
export const BOARD_CONTROL_ICONS: Record<BoardControlIcon, LucideIcon> = {
  reset: ChevronFirst,
  back: ChevronLeft,
  forward: ChevronRight,
  fastForward: ChevronsRight,
  flip: Repeat2,
};

/**
 * Icon-over-label column, byte-identical to `BotGameMobileBar`'s own button
 * class so the two mobile bars read as the same furniture.
 * Exported for bars that add their own labelled column beside the controls
 * (the Train reveal's Analyze).
 */
export const LABELLED_BUTTON_CLASS = 'h-auto flex-1 flex-col gap-1 px-1 py-2';

interface BoardControlsLayout {
  variant: 'ghost' | typeof TILE_BUTTON_VARIANT;
  buttonSizeClass: string;
  surfaceClass: string;
  iconSize: string;
  iconStroke: number;
}

const TILE_LAYOUT: BoardControlsLayout = {
  variant: TILE_BUTTON_VARIANT,
  buttonSizeClass: TILE_BUTTON_CLASS,
  surfaceClass: 'gap-1.5',
  iconSize: TILE_ICON_CLASS,
  iconStroke: TILE_ICON_STROKE,
};

/** All of the bar's class-resolution branching, kept out of the component body. */
function resolveLayout(
  props: Pick<BoardControlsProps, 'flat' | 'labels' | 'vertical' | 'size' | 'buttonClassName'>,
): BoardControlsLayout {
  const { flat = false, labels = false, vertical = false, size, buttonClassName } = props;
  const resolvedSize = size ?? (vertical ? 'lg' : 'sm');
  if (resolvedSize === 'tile' && !buttonClassName) return TILE_LAYOUT;
  // flat (mobile /analysis footer) reads like the main nav bar: each control fills an
  // equal share of the width (flex-1) with a tall 48px tap target, unless the caller
  // pins an explicit size/buttonClassName (larger tap targets).
  const navStyle = flat && !buttonClassName && !size;
  // flat drops the charcoal pill so the bar reads like the main nav.
  const surfaceClass = flat ? '' : 'rounded-lg charcoal-texture';
  // Match the main nav icon size (h-5) on the flat mobile bar; keep h-4 on the
  // smaller desktop/vertical pills.
  const iconSize = labels || navStyle ? 'h-5 w-5' : 'h-4 w-4';
  if (labels) return { variant: 'ghost', buttonSizeClass: LABELLED_BUTTON_CLASS, surfaceClass, iconSize, iconStroke: DEFAULT_ICON_STROKE };
  const buttonSizeClass =
    buttonClassName ?? (navStyle ? 'flex-1 h-12' : SIZE_CLASSES[resolvedSize]);
  return { variant: 'ghost', buttonSizeClass, surfaceClass, iconSize, iconStroke: DEFAULT_ICON_STROKE };
}

interface ControlButtonProps {
  layout: BoardControlsLayout;
  /** Rendered under the icon only when the bar is in `labels` mode. */
  label: string | null;
  /** Tooltip text, and the button's `aria-label` in every mode — a visible
   * label never replaces it, so existing `getByLabelText` assertions hold. */
  tooltip: string;
  testId: string;
  icon: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  className?: string;
}

/** One control in the bar; the visible-label arm lives here only. */
function ControlButton({
  layout,
  label,
  tooltip,
  testId,
  icon,
  onClick,
  disabled = false,
  className,
}: ControlButtonProps): ReactElement {
  return (
    <Tooltip content={tooltip}>
      <Button
        variant={layout.variant}
        // A labelled control is a column, not a square, so it must not take the
        // fixed-size `icon` variant.
        size={label === null ? 'icon' : undefined}
        className={cn(layout.variant === 'ghost' && 'hover:bg-accent', layout.buttonSizeClass, className)}
        onClick={onClick}
        disabled={disabled}
        aria-label={tooltip}
        data-testid={testId}
      >
        {icon}
        {label !== null && <span className="text-sm">{label}</span>}
      </Button>
    </Tooltip>
  );
}

const { reset: ResetIcon, back: BackIcon, forward: ForwardIcon, fastForward: FastForwardIcon, flip: FlipIcon } =
  BOARD_CONTROL_ICONS;

export function BoardControls({
  onBack,
  onForward,
  onReset,
  onFlip,
  canGoBack,
  canReset,
  canGoForward,
  onFastForward,
  canFastForward,
  infoSlot,
  vertical = false,
  size,
  buttonClassName,
  className,
  flat = false,
  labels = false,
  forwardLabel = 'Next',
  stepButtonClassName,
}: BoardControlsProps) {
  const layout = resolveLayout({ flat, labels, vertical, size, buttonClassName });
  // Short one-word labels: the mobile footer fits five columns on a 360px phone,
  // so "Fast forward to next key moment" reads as "Jump" there while the full
  // wording stays on the tooltip and the aria-label.
  const label = (text: string): string | null => (labels ? text : null);
  return (
    <div
      className={cn(
        'flex items-center justify-evenly',
        layout.surfaceClass,
        vertical && 'flex-col',
        className,
      )}
    >
      <ControlButton
        layout={layout}
        label={label('Start')}
        tooltip="Reset to start"
        testId="board-btn-reset"
        icon={<ResetIcon className={layout.iconSize} strokeWidth={layout.iconStroke} />}
        onClick={onReset}
        disabled={!(canReset ?? canGoBack)}
      />
      <ControlButton
        layout={layout}
        label={label('Back')}
        tooltip="Previous move"
        testId="board-btn-back"
        icon={<BackIcon className={layout.iconSize} strokeWidth={layout.iconStroke} />}
        onClick={onBack}
        disabled={!canGoBack}
        className={stepButtonClassName}
      />
      <ControlButton
        layout={layout}
        label={label(forwardLabel)}
        tooltip="Next move"
        testId="board-btn-forward"
        icon={<ForwardIcon className={layout.iconSize} strokeWidth={layout.iconStroke} />}
        onClick={onForward}
        disabled={!canGoForward}
        className={stepButtonClassName}
      />
      {onFastForward && (
        <ControlButton
          layout={layout}
          label={label('Jump')}
          tooltip="Fast forward to next key moment"
          testId="board-btn-fast-forward"
          icon={<FastForwardIcon className={layout.iconSize} strokeWidth={layout.iconStroke} />}
          onClick={onFastForward}
          disabled={!canFastForward}
        />
      )}
      {onFlip && (
        <ControlButton
          layout={layout}
          label={label('Flip')}
          tooltip="Flip board"
          testId="board-btn-flip"
          icon={<FlipIcon className={layout.iconSize} strokeWidth={layout.iconStroke} />}
          onClick={() => {
            onFlip();
            trackFeature('board-tool', { target: 'flip' });
          }}
        />
      )}
      {infoSlot}
    </div>
  );
}
