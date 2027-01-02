/**
 * ExplainBar — the move-info strip (SEED-208): the move list card's footer in every layout, on the
 * Moves tab only (Phase 267 D-04). Presentational
 * only; state comes from `useExplainBar`, and Umami tracking lives in that hook's click
 * handlers.
 *
 * Phase 245 UAT replaced the single Explain button with two named lines:
 *   - Best: undo the mistake and play the better move (the MISSED line).
 *   - Punish: the refutation of the mistake (the ALLOWED line).
 * The headline (move, severity badge and the tactics as colored text, e.g.
 * "c3 [blunder badge]: missed discovered-attack in 2"; a blunder without tactics names its facepalm
 * score instead, "Qf6+ [facepalm badge] (76%): Facepalm") takes the full width, up to two lines, with
 * Best and Punish in equal halves on a row under it (Phase 270 D-01, D-14). Inside a line the
 * headline stays and the row holds the line stepper then Done (the other line's button is hidden
 * there). A move without lines keeps the one-row strip, so the strip only grows when buttons show
 * (D-13). It is the move list card's footer: the phone board reserves a fixed one-row height for it
 * (EXPLAIN_BAR_PX in lib/analysisTakeoverBoard.ts) and the wider layouts none, so the growth never
 * resizes the board, it only shows fewer move rows.
 * Clickable tactic chips live in the move list only.
 * Copy is neutral (never "your move"): `is_user` is the game OWNER and the viewer may
 * be someone else.
 */

import type { CSSProperties, ReactElement, ReactNode } from 'react';
import { ChevronLeft, ChevronRight, Star, Swords } from 'lucide-react';
import { Button } from '@/components/ui/button';
import { cn } from '@/lib/utils';
import { FACEPALM_HIGH_CUTOFF } from '@/lib/facepalm';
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
import { SparringBreakdown } from '@/components/analysis/SparringReviewChips';
import type { TurnBreakdown } from '@/lib/sparringReview';

/** The footer row of the move list card. One layout since Phase 267 (D-04): the strip used to
 *  sit in its own card under the board controls (768-1199px) and above the phone footer. */
const FOOTER_ROW_CLASS = 'border-t border-border px-2 py-2';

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

/** Every button on the button row takes an equal share of its half (D-14): Best | Punish, or
 *  Back + Forward | Done inside a line. */
const ROW_BUTTON_CLASS = 'min-w-0 flex-1';

const TACTIC_SEPARATOR = ', ';
/** Between the tactics and the type part, as in the avatar's game-move line. */
const TYPE_SEPARATOR = ', ';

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
  /**
   * What to show when there are no Best / Punish lines for the current move (lib/moveInfo.ts):
   * the move and its badge, no buttons. Every layout passes it, phones included (Phase 267 D-16).
   */
  moveInfo?: MoveInfo | null;
  /**
   * The Pending / Analyzing badge, at the right end of the button-less strip. Phones only: their
   * eval chart slot, with its own badge, is on the Eval tab, so on the Moves tab (the default)
   * nothing said that the move verdicts are still to come. The strip has no buttons while a game
   * is unanalyzed, so the other states don't take it.
   */
  pendingBadge?: ReactNode;
  /** A Sparring turn's points (Phase 288 D-73), in the place of everything else. */
  sparringTurn?: TurnBreakdown | null;
  /** The turn's "Disagree?" button (Phase 292), at the right end of the strip. */
  sparringAction?: ReactNode;
  /**
   * The turn is only the chip under the mouse. The strip then keeps its height: a strip that
   * lost its button row would let the move list grow, and at its lower end the list would scroll
   * the chip away from under the mouse, over and over.
   */
  isSparringPreview?: boolean;
};

/**
 * The `accent-outline` Button variant reads its color from `--btn-accent`: green for the
 * Best (missed) line, blue for the Punish (allowed) line, the colors of the two arrows the
 * board draws (Phase 276 D-07, revised by the owner). Best / Punish and, inside an opened
 * line, the stepper and Done all take it, so the row tells which line is open.
 */
function lineAccentStyle(orientation: ExplainOrientation): CSSProperties {
  return { '--btn-accent': TACTIC_COLOR[orientation] } as CSSProperties;
}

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
      variant="accent-outline"
      size="lg"
      className={ROW_BUTTON_CLASS}
      style={lineAccentStyle(orientation)}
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

function LineStepper({
  stepper,
  orientation,
}: {
  stepper: ExplainLineStepper;
  orientation: ExplainOrientation;
}): ReactElement {
  const accent = lineAccentStyle(orientation);
  return (
    <div data-testid="analysis-explain-stepper" className="flex min-w-0 flex-1 items-center gap-1">
      <Button
        type="button"
        variant="accent-outline"
        size="icon-lg"
        className={ROW_BUTTON_CLASS}
        style={accent}
        aria-label="Previous move in line"
        data-testid="btn-analysis-explain-line-back"
        disabled={!stepper.canBack}
        onClick={stepper.onBack}
      >
        <ChevronLeft aria-hidden="true" />
      </Button>
      <Button
        type="button"
        variant="accent-outline"
        size="icon-lg"
        className={ROW_BUTTON_CLASS}
        style={accent}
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
  state: 'explain' | 'got-it' | 'info' | 'sparring';
  orientation?: ExplainOrientation;
  children: ReactNode;
};

/** Same root and classes in every state: a column of the headline row and, with buttons, the button row. */
function BarShell({ state, orientation, children }: BarShellProps): ReactElement {
  return (
    <div
      data-testid="analysis-explain-bar"
      data-state={state}
      data-orientation={orientation}
      className={cn('flex shrink-0 flex-col gap-2', FOOTER_ROW_CLASS)}
    >
      {children}
    </div>
  );
}

/** The row under the headline: Best / Punish, or the line stepper and Done. */
function ButtonRow({ children }: { children: ReactNode }): ReactElement {
  return (
    <div data-testid="analysis-explain-buttons" className="flex items-center gap-2">
      {children}
    </div>
  );
}

// relative -top-0.5: align-text-bottom alone sat the 16px badge 2px low against the move's
// capitals. A vertical-align offset would raise it past the tight line box and grow the row (the
// strip's height would then change between moves), and only the 2px above it are free before the
// line-clamp overflow clips it; relative positioning moves it without touching layout.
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

/** The headline's kind word for a scored blunder without a type part: Facepalm at or above the cut. */
function blunderKindWord(facepalmPct: number | undefined): string {
  return facepalmPct != null && facepalmPct >= FACEPALM_HIGH_CUTOFF ? 'Facepalm' : SEVERITY_NOUN.blunder;
}

/**
 * Same headline in both states, so it stays put when a line opens or closes.
 *
 * One inline text flow: move, badge and colon, then the tactics on the same first line, wrapping
 * under the move. A scored blunder (facepalm "???" or plain "??") always carries its score in
 * parentheses after the badge, also with tactics ("c3 ?? (40%): missed discovered-attack in 2").
 * The type part follows the tactics ("Nd7 ?? (40%): allowed pin in 3, loses material"), as in the
 * avatar's game-move line, unless a tactic already says it (explainBar `typePartCovered`). It
 * used to show only without tactics, when the headline shared its row with the buttons (owner,
 * 2026-12-02, after Phase 270). Last, so a too-long headline clips the type part, never a tactic.
 * With neither tactics nor a type part the kind word follows the colon ("exd6 ?? (2%): Blunder",
 * "Facepalm" at or above the cut).
 * The score is neutral text, never tinted. At most two lines; normal wrapping only breaks at spaces and
 * after hyphens ("discovered-|attack"), and line-clamp ellipsizes the rest.
 * leading-tight!: the unlayered mobile .text-sm bump in index.css (line-height 1.5rem)
 * otherwise beats the utility, and two 24px lines would make the headline taller than the
 * one-row strip's 36px. max-h-10: the mono move's font metrics add ~1px to the line box.
 */
function Headline({ headline }: { headline: ExplainHeadline }): ReactElement {
  const hasTactics = headline.tactics.length > 0;
  const showScore = headline.facepalmPct != null;
  // The type part shows with or without tactics; the kind word only when nothing else follows.
  const typeText = showScore ? headline.typeText : undefined;
  const showKind = showScore && !hasTactics && typeText === undefined;
  // The score sits in parentheses after the badge ("Qc5 ??? (92%): loses material"): the long
  // missed-material wording with "Facepalm score 92%" needed three lines next to the Best / Punish
  // buttons and the clamp cut the score off (266 D-17, owner 2026-11-28). Without a type part the
  // spelled-out "Facepalm score 2%" still got cut off on small screens, so the kind word replaces
  // it ("exd6 ?? (2%): Blunder", owner 2026-11-30).
  const kindText = blunderKindWord(headline.facepalmPct);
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
        {showScore && (
          <span data-testid="analysis-explain-facepalm" className="text-foreground">
            {' '}
            ({headline.facepalmPct}%)
          </span>
        )}
        {(showScore || hasTactics) && ':'}
      </span>
      {(showScore || hasTactics) && ' '}
      <TacticText tactics={headline.tactics} />
      {/* Phase 266: what the blunder loses or misses, in the avatar's words, after the tactics. */}
      {typeText !== undefined && (
        <span data-testid="analysis-explain-type" className="text-foreground">
          {hasTactics && TYPE_SEPARATOR}
          {typeText}
        </span>
      )}
      {/* Nothing else to say: the kind word (Blunder / Facepalm) stands in. */}
      {showKind && (
        <span data-testid="analysis-explain-kind" className="text-foreground">
          {kindText}
        </span>
      )}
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

/**
 * The headline's full-width row. min-h-10: the two-line headline's cap (max-h-10, two 20px lines
 * at the phone frame's 16px text-sm), so a one-line and a two-line headline give the strip the
 * same height and the move list doesn't shift between such moves (Phase 270 review). The board
 * is not involved: it never sizes from the strip's actual height (D-13, D-16).
 */
function HeadlineRow({ children }: { children: ReactNode }): ReactElement {
  return <div className="flex min-h-10 min-w-0 items-center">{children}</div>;
}

/** Label of the root node, where there is no move to describe. */
const START_LABEL = 'Starting position';

/** The button-less strip's content for the current node. */
function MoveInfoContent({ info }: { info: MoveInfo }): ReactElement {
  if (info.kind === 'flaw') return <Headline headline={info.headline} />;
  if (info.kind === 'quality') return <MoveInfoHeadline info={info} />;
  return (
    <span data-testid="analysis-move-info-start" className="min-w-0 flex-1 text-sm leading-tight! text-muted-foreground">
      {START_LABEL}
    </span>
  );
}

export function ExplainBar({
  sparringTurn = null,
  sparringAction = null,
  isSparringPreview = false,
  ...props
}: ExplainBarProps): ReactElement | null {
  if (sparringTurn === null) return <MoveStrip {...props} />;
  const hasButtonRow = isSparringPreview && props.state.kind !== 'hidden';
  return (
    <BarShell state="sparring">
      <HeadlineRow>
        <SparringBreakdown turn={sparringTurn} isPreview={isSparringPreview} pendingBadge={props.pendingBadge} />
        {sparringAction}
      </HeadlineRow>
      {hasButtonRow && <div aria-hidden="true" className="h-9" data-testid="analysis-explain-buttons-room" />}
    </BarShell>
  );
}

/** The strip of the move on the board. */
function MoveStrip({
  state,
  onOpenLine,
  onGotIt,
  stepper,
  moveInfo = null,
  pendingBadge,
}: Omit<ExplainBarProps, 'sparringTurn' | 'sparringAction' | 'isSparringPreview'>): ReactElement | null {
  if (state.kind === 'hidden') {
    if (moveInfo === null) return null;
    return (
      <BarShell state="info">
        <HeadlineRow>
          <MoveInfoContent info={moveInfo} />
          {pendingBadge != null && <span className="ml-2 flex shrink-0">{pendingBadge}</span>}
        </HeadlineRow>
      </BarShell>
    );
  }
  if (state.kind === 'got-it') {
    return (
      <BarShell state="got-it" orientation={state.line.orientation}>
        {/* No headline (no mistake/blunder marker at the line's ply): the button row alone. */}
        {state.headline !== null && (
          <HeadlineRow>
            <Headline headline={state.headline} />
          </HeadlineRow>
        )}
        <ButtonRow>
          <LineStepper stepper={stepper} orientation={state.line.orientation} />
          <Button
            type="button"
            variant="accent-outline"
            size="lg"
            className={ROW_BUTTON_CLASS}
            style={lineAccentStyle(state.line.orientation)}
            data-testid="btn-analysis-explain-got-it"
            onClick={onGotIt}
          >
            {GOT_IT_LABEL}
          </Button>
        </ButtonRow>
      </BarShell>
    );
  }
  return (
    <BarShell state="explain">
      <HeadlineRow>
        <Headline headline={state} />
      </HeadlineRow>
      <ButtonRow>
        {LINE_ORDER.map((orientation) => (
          <LineButton
            key={orientation}
            orientation={orientation}
            disabled={state.pending !== null || !state.usable[orientation]}
            busy={state.pending === orientation}
            onOpenLine={onOpenLine}
          />
        ))}
      </ButtonRow>
    </BarShell>
  );
}
