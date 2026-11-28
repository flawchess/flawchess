/**
 * ExplainBar — the contextual flaw bar (SEED-208) under the move list. Presentational
 * only; state comes from `useExplainBar`, and Umami tracking lives in that hook's click
 * handlers.
 *
 * Phase 245 UAT replaced the single Explain button with two named lines:
 *   - Best: undo the mistake and play the better move (the MISSED line).
 *   - Punish: the refutation of the mistake (the ALLOWED line).
 * One row: the headline (move, severity badge and the tactics as colored text, e.g.
 * "c3 [blunder badge]: missed discovered-attack in 2"; a blunder without tactics names its facepalm
 * score instead, "Qf6+ [facepalm badge]: Facepalm score 76%", up to two lines) then both buttons. Inside a
 * line the headline stays and the buttons become a line stepper then Got it (the other
 * line's button is hidden there).
 * Clickable tactic chips live in the move list only.
 * Copy is neutral (never "your move"): `is_user` is the game OWNER and the viewer may
 * be someone else.
 */

import type { ReactElement, ReactNode } from 'react';
import { ChevronLeft, ChevronRight, Star, Swords } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { cn } from '@/lib/utils';
import { MoveQualityIcon } from '@/components/icons/MoveQualityIcon';
import { FacepalmBlunderIcon } from '@/components/icons/SeverityGlyphIcon';
import { BookIcon } from '@/components/icons/BookIcon';
import { FacepalmGlyphBadge } from '@/components/analysis/FacepalmGlyphBadge';
import { GemMoveBadge } from '@/components/analysis/GemMoveBadge';
import type { MoveInfo, MoveInfoQuality, MoveRarity } from '@/lib/moveInfo';
import { TACTIC_COLOR } from '@/lib/explainBar';
import type {
  ExplainBarState,
  ExplainHeadline,
  ExplainOrientation,
  ExplainSeverity,
  ExplainTactic,
} from '@/lib/explainBar';
import type { ExplainLineStepper } from '@/hooks/analysis/useExplainBar';

type ExplainBarPlacement = 'desktop' | 'mid' | 'mobile';

// desktop: footer row inside the move-list Card. mid: its own Card under the board
// controls. mobile: a row directly above analysis-mobile-footer, mirroring that footer's
// border and background.
const PLACEMENT_CLASS: Record<ExplainBarPlacement, string> = {
  desktop: 'border-t border-border px-2 py-2',
  mid: 'w-full px-2 py-2',
  mobile: 'border-t border-border bg-background px-2 py-2',
};

/** Headline fallback when the marker has no SAN (the badge alone would read as nothing). */
const SEVERITY_NOUN: Record<ExplainSeverity, string> = {
  blunder: 'Blunder',
  mistake: 'Mistake',
};

/** Button copy, testid and icon per line. Best first: it starts one ply earlier. */
const LINE_BUTTON: Record<ExplainOrientation, { label: string; testId: string; icon: typeof Star }> = {
  missed: { label: 'Best', testId: 'btn-analysis-explain-best', icon: Star },
  allowed: { label: 'Punish', testId: 'btn-analysis-explain-punish', icon: Swords },
};
const LINE_ORDER: readonly ExplainOrientation[] = ['missed', 'allowed'];

const GOT_IT_LABEL = 'Done';

/** Line stepper buttons: wider than the square icon-lg (size-9) to use the room the
 *  shorter, icon-less Done button frees up. */
const STEPPER_BUTTON_CLASS = 'w-11';

const TACTIC_SEPARATOR = ', ';

/** Inline text (not a flex item), so it continues the headline's first line and wraps under the move. */
function TacticText({ tactics }: { tactics: ExplainTactic[] }): ReactElement | null {
  if (tactics.length === 0) return null;
  return (
    <span data-testid="analysis-explain-tactics">
      {tactics.map((t, i) => (
        <span key={t.orientation} data-orientation={t.orientation} style={{ color: TACTIC_COLOR[t.orientation] }}>
          {i > 0 && TACTIC_SEPARATOR}
          {t.text}
        </span>
      ))}
    </span>
  );
}

type ExplainBarProps = {
  state: ExplainBarState;
  onOpenLine: (orientation: ExplainOrientation) => void;
  onGotIt: () => void;
  stepper: ExplainLineStepper;
  placement: ExplainBarPlacement;
  /**
   * What to show when there are no Best / Punish lines for the current move (lib/moveInfo.ts):
   * the move and its badge, no buttons. Passed by the mid and desktop placements only; phones
   * keep the flaw-only bar.
   */
  moveInfo?: MoveInfo | null;
};

/** The word after the badge on a move without Best / Punish lines. */
const MOVE_INFO_LABEL: Record<MoveInfoQuality, string> = {
  blunder: 'Blunder',
  mistake: 'Mistake',
  inaccuracy: 'Inaccuracy',
  gem: 'Gem',
  great: 'Great move',
  best: 'Best move',
  good: 'Good move',
  book: 'Book move',
};

function LineButton({
  orientation,
  disabled,
  busy,
  onOpenLine,
}: {
  orientation: ExplainOrientation;
  disabled: boolean;
  busy: boolean;
  onOpenLine: (orientation: ExplainOrientation) => void;
}): ReactElement {
  const { label, testId, icon: Icon } = LINE_BUTTON[orientation];
  return (
    <Button
      type="button"
      variant="brand-outline"
      size="lg"
      data-testid={testId}
      disabled={disabled}
      aria-busy={busy || undefined}
      onClick={() => onOpenLine(orientation)}
    >
      <Icon data-icon="inline-start" aria-hidden="true" />
      {label}
    </Button>
  );
}

function LineStepper({ stepper }: { stepper: ExplainLineStepper }): ReactElement {
  return (
    <div data-testid="analysis-explain-stepper" className="flex shrink-0 items-center gap-1">
      <Button
        type="button"
        variant="brand-outline"
        size="icon-lg"
        className={STEPPER_BUTTON_CLASS}
        aria-label="Previous move in line"
        data-testid="btn-analysis-explain-line-back"
        disabled={!stepper.canBack}
        onClick={stepper.onBack}
      >
        <ChevronLeft aria-hidden="true" />
      </Button>
      <Button
        type="button"
        variant="brand-outline"
        size="icon-lg"
        className={STEPPER_BUTTON_CLASS}
        aria-label="Next move in line"
        data-testid="btn-analysis-explain-line-forward"
        disabled={!stepper.canForward}
        onClick={stepper.onForward}
      >
        <ChevronRight aria-hidden="true" />
      </Button>
    </div>
  );
}

type BarShellProps = {
  state: 'explain' | 'got-it' | 'info';
  orientation?: ExplainOrientation;
  placement: ExplainBarPlacement;
  children: ReactNode;
};

/** Same root, classes and row structure for both states, so the swap never shifts the row height. */
function BarShell({ state, orientation, placement, children }: BarShellProps): ReactElement {
  // The mid placement is a charcoal Card (matches the BoardControls Card it sits under);
  // the other placements are plain rows.
  const Root = placement === 'mid' ? Card : 'div';
  return (
    <Root
      data-testid="analysis-explain-bar"
      data-state={state}
      data-orientation={orientation}
      data-placement={placement}
      className={cn('flex shrink-0 items-center gap-2', PLACEMENT_CLASS[placement])}
    >
      {children}
    </Root>
  );
}

// relative -top-0.5: align-text-bottom alone sat the 16px badge 2px low against the move's
// capitals. A vertical-align offset would raise it past the tight line box and grow the row (a
// height change between moves resizes the fitted board), and only the 2px above it are free
// before the line-clamp overflow clips it; relative positioning moves it without touching layout.
const HEADLINE_BADGE_CLASS = 'relative -top-0.5 ml-1.5 inline-block size-4 align-text-bottom';

/** Testid (and Umami popover-open target) of the headline badge's facepalm popover. */
const HEADLINE_FACEPALM_POPOVER_TESTID = 'analysis-explain-facepalm-popover';

/**
 * The headline's severity badge. A blunder with score and type opens the facepalm explanation,
 * like its glyph in the move list (FacepalmGlyphBadge picks "??" or "???"); anything else is a
 * plain severity glyph.
 */
function HeadlineBadge({ headline }: { headline: ExplainHeadline }): ReactElement {
  const badge = headline.facepalmBadge;
  if (badge === undefined) return <MoveQualityIcon quality={headline.severity} className={HEADLINE_BADGE_CLASS} />;
  return (
    <FacepalmGlyphBadge
      score={badge.score}
      typeLine={badge.typeLine}
      byOpponent={badge.byOpponent}
      className={HEADLINE_BADGE_CLASS}
      testId={HEADLINE_FACEPALM_POPOVER_TESTID}
      // Same line placement as the plain glyph (HEADLINE_BADGE_CLASS), so the popover badge sits
      // at the same height and stays inside the line-clamp box.
      alignClassName="align-text-bottom"
    />
  );
}

/**
 * Same headline in both states, so it stays put when a line opens or closes.
 *
 * One inline text flow: move, badge and colon, then the tactics on the same first line, wrapping
 * under the move. A blunder (facepalm "???" or plain "??") names its facepalm score only when it has
 * no tactics: the two together overflowed the two lines next to the buttons and clipped the tactic.
 * With a type part the score sits in parentheses after the badge, without one it is spelled out.
 * The score is neutral text, never tinted. At most two lines; normal wrapping only breaks at spaces and
 * after hyphens ("discovered-|attack"), and line-clamp ellipsizes the rest.
 * leading-tight!: the unlayered mobile .text-sm bump in index.css (line-height 1.5rem)
 * otherwise beats the utility, and two 24px lines outgrow the button row. max-h-10: the
 * mono move's font metrics add ~1px to the line box, which would make the row taller
 * than the button height.
 */
function Headline({ headline }: { headline: ExplainHeadline }): ReactElement {
  const hasTactics = headline.tactics.length > 0;
  const showScore = headline.facepalmPct != null && !hasTactics;
  // With a type part the score moves into parentheses after the badge ("Qc5 ??? (92%): loses
  // material"): the long missed-material wording with "Facepalm score 92%" needed three lines next to
  // the Best / Punish buttons and the clamp cut the score off (266 D-17, owner 2026-11-28).
  const typeText = showScore ? headline.typeText : undefined;
  const scoreText = `Facepalm score ${headline.facepalmPct}%`;
  return (
    <span
      data-testid="analysis-explain-headline"
      data-severity={headline.severity}
      className="line-clamp-2 max-h-10 min-w-0 flex-1 text-sm leading-tight!"
    >
      {/* nowrap: the move, its badge and the colon always stay together on line one. */}
      <span className="whitespace-nowrap">
        <span
          data-testid="analysis-explain-headline-text"
          className={cn(headline.san !== null && 'font-mono font-bold text-foreground')}
        >
          {headline.san ?? SEVERITY_NOUN[headline.severity]}
        </span>
        <HeadlineBadge headline={headline} />
        {typeText !== undefined && (
          <span data-testid="analysis-explain-facepalm" className="text-foreground">
            {' '}
            ({headline.facepalmPct}%)
          </span>
        )}
        {(showScore || hasTactics) && ':'}
      </span>
      {(showScore || hasTactics) && ' '}
      {/* Phase 266: what the blunder loses or misses, in the avatar's words. */}
      {typeText !== undefined && (
        <span data-testid="analysis-explain-type" className="text-foreground">
          {typeText}
        </span>
      )}
      {/* No type part: the score is the headline's only item, so it is spelled out. */}
      {showScore && typeText === undefined && (
        <span data-testid="analysis-explain-facepalm" className="whitespace-nowrap text-foreground">
          {scoreText}
        </span>
      )}
      <TacticText tactics={headline.tactics} />
    </span>
  );
}

/**
 * Rarity in words after a gem's / great move's label. Deliberately vague: the Maia probability is
 * an estimate (realistic for blitz only), so the number stays in the badge popover.
 */
const RARITY_PHRASE: Record<MoveRarity['tier'], string> = {
  gem: 'rarely found',
  great: 'often missed',
};

/** The words after the badge: the label, plus the rarity at the detection ELO for a gem / great. */
function moveInfoLabel(quality: MoveInfoQuality, rarity: MoveRarity | undefined): string {
  const label = MOVE_INFO_LABEL[quality];
  if (rarity === undefined || rarity.elo === null) return label;
  return `${label}, ${RARITY_PHRASE[rarity.tier]} at ${rarity.elo} ELO`;
}

/** The badge for a move without Best / Punish lines, the same glyph the board draws. */
function MoveInfoBadge({
  quality,
  facepalm,
  rarity,
}: {
  quality: MoveInfoQuality;
  facepalm: boolean;
  rarity: MoveRarity | undefined;
}): ReactElement {
  // A gem / great with detection data opens the same popover as its move-list badge.
  if (rarity !== undefined) {
    return (
      <GemMoveBadge
        className={HEADLINE_BADGE_CLASS}
        maiaProbability={rarity.maiaProbability}
        elo={rarity.elo}
        byOpponent={rarity.byOpponent}
        tier={rarity.tier}
        testId={`analysis-move-info-${rarity.tier}-popover`}
        alignClassName="align-text-bottom"
      />
    );
  }
  if (quality === 'book') return <BookIcon className={HEADLINE_BADGE_CLASS} />;
  if (quality === 'blunder' && facepalm) return <FacepalmBlunderIcon className={HEADLINE_BADGE_CLASS} />;
  return <MoveQualityIcon quality={quality} className={HEADLINE_BADGE_CLASS} />;
}

/** Headline of a move without Best / Punish lines: move, badge and what the badge means. */
function MoveInfoHeadline({ info }: { info: Extract<MoveInfo, { kind: 'quality' }> }): ReactElement {
  return (
    <span
      data-testid="analysis-move-info-headline"
      data-quality={info.quality ?? undefined}
      className="line-clamp-2 max-h-10 min-w-0 flex-1 text-sm leading-tight!"
    >
      <span className="whitespace-nowrap">
        <span className="font-mono font-bold text-foreground">{info.san}</span>
        {info.quality !== null && <MoveInfoBadge quality={info.quality} facepalm={info.facepalm} rarity={info.rarity} />}
        {info.quality !== null && ':'}
      </span>
      {info.quality !== null && <span className="text-foreground"> {moveInfoLabel(info.quality, info.rarity)}</span>}
    </span>
  );
}

export function ExplainBar({
  state,
  onOpenLine,
  onGotIt,
  stepper,
  placement,
  moveInfo = null,
}: ExplainBarProps): ReactElement | null {
  if (state.kind === 'hidden') {
    if (moveInfo === null) return null;
    return (
      <BarShell state="info" placement={placement}>
        {/* min-h-9: the lg buttons' height (36px), so the button-less row is as tall as the Best /
            Punish row and the strip keeps its height from move to move. */}
        <span className="flex min-h-9 min-w-0 flex-1 items-center">
          {moveInfo.kind === 'flaw' ? <Headline headline={moveInfo.headline} /> : <MoveInfoHeadline info={moveInfo} />}
        </span>
      </BarShell>
    );
  }
  if (state.kind === 'got-it') {
    return (
      <BarShell state="got-it" orientation={state.line.orientation} placement={placement}>
        {/* No headline (no mistake/blunder marker at the line's ply): a spacer keeps the
            stepper and Got it on the right. */}
        {state.headline !== null ? <Headline headline={state.headline} /> : <span className="flex-1" />}
        <LineStepper stepper={stepper} />
        <Button type="button" variant="brand-outline" size="lg" data-testid="btn-analysis-explain-got-it" onClick={onGotIt}>
          {GOT_IT_LABEL}
        </Button>
      </BarShell>
    );
  }
  return (
    <BarShell state="explain" placement={placement}>
      <Headline headline={state} />
      {LINE_ORDER.map((orientation) => (
        <LineButton
          key={orientation}
          orientation={orientation}
          disabled={state.pending !== null || !state.usable[orientation]}
          busy={state.pending === orientation}
          onOpenLine={onOpenLine}
        />
      ))}
    </BarShell>
  );
}
