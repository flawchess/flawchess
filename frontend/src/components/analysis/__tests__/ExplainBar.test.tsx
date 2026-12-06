// @vitest-environment jsdom
/**
 * ExplainBar component coverage: states, static copy, the Best / Punish buttons, the
 * line stepper, the move list card footer row and the absence of in-component analytics (tracking
 * lives in useExplainBar).
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { ExplainBar } from '../ExplainBar';
import type { ExplainBarState } from '@/lib/explainBar';
import type { MoveInfo } from '@/lib/moveInfo';
import { TAC_ALLOWED, TAC_MISSED } from '@/lib/theme';
import { FACEPALM_HIGH_CUTOFF, toFacepalmPct } from '@/lib/facepalm';
import type { ExplainLineStepper } from '@/hooks/analysis/useExplainBar';

let track: ReturnType<typeof vi.fn>;

beforeEach(() => {
  track = vi.fn();
  window.umami = { track, identify: vi.fn() };
});

afterEach(() => {
  cleanup();
  delete window.umami;
});

/** A facepalm score at the cut, in whole percent. */
const FACEPALM_PCT = toFacepalmPct(FACEPALM_HIGH_CUTOFF / 100);
const ORDINARY_BLUNDER_SCORE = (FACEPALM_HIGH_CUTOFF - 30) / 100;
const ORDINARY_BLUNDER_PCT = toFacepalmPct(ORDINARY_BLUNDER_SCORE);
const FACEPALM_BADGE = { score: FACEPALM_HIGH_CUTOFF / 100, typeLine: 'missed_material', byOpponent: false } as const;

const EXPLAIN_BLUNDER: ExplainBarState = {
  kind: 'explain',
  ply: 2,
  san: 'Qh5',
  severity: 'blunder',
  tactics: [],
  usable: { missed: true, allowed: true },
  pending: null,
};

const GOT_IT_MISSED: ExplainBarState = {
  kind: 'got-it',
  line: { rootNodeId: 5, ply: 2, orientation: 'missed' },
  headline: null,
};

function makeStepper(overrides: Partial<ExplainLineStepper> = {}): ExplainLineStepper {
  return { canBack: true, canForward: true, onBack: vi.fn(), onForward: vi.fn(), ...overrides };
}

type Handlers = {
  onOpenLine: ReturnType<typeof vi.fn>;
  onGotIt: ReturnType<typeof vi.fn>;
  stepper: ExplainLineStepper;
};

function renderBar(
  state: ExplainBarState,
  stepper: ExplainLineStepper = makeStepper(),
): Handlers {
  const onOpenLine = vi.fn();
  const onGotIt = vi.fn();
  render(
    <ExplainBar
      state={state}
      onOpenLine={onOpenLine}
      onGotIt={onGotIt}
      stepper={stepper}
    />,
  );
  return { onOpenLine, onGotIt, stepper };
}

describe('ExplainBar explain state', () => {
  it('renders nothing for hidden', () => {
    renderBar({ kind: 'hidden' });
    expect(screen.queryByTestId('analysis-explain-bar')).toBeNull();
  });

  it('headline shows the move, then its severity icon, then Best and Punish in that order', () => {
    renderBar(EXPLAIN_BLUNDER);
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.getAttribute('data-state')).toBe('explain');
    const headline = within(bar).getByTestId('analysis-explain-headline');
    expect(headline.getAttribute('data-severity')).toBe('blunder');
    expect(headline.querySelector('svg')).not.toBeNull();
    expect(within(bar).getByTestId('analysis-explain-headline-text').textContent).toBe('Qh5');
    const buttons = within(bar).getAllByRole('button');
    expect(buttons.map((b) => b.getAttribute('data-testid'))).toEqual([
      'btn-analysis-explain-best',
      'btn-analysis-explain-punish',
    ]);
    expect(within(bar).getByRole('button', { name: 'Best' })).toBe(buttons[0]);
    expect(within(bar).getByRole('button', { name: 'Punish' })).toBe(buttons[1]);
    expect(buttons[0]?.querySelector('svg')).not.toBeNull();
    // No tactics: no colon, no tactic text.
    expect(within(bar).queryByTestId('analysis-explain-tactics')).toBeNull();
    expect(headline.textContent).toBe('Qh5??');
  });

  it('tactics render as colored text after the move and badge, not as buttons', () => {
    renderBar({
      ...EXPLAIN_BLUNDER,
      san: 'c3',
      tactics: [
        { orientation: 'missed', text: 'missed discovered-attack in 2' },
        { orientation: 'allowed', text: 'allowed fork in 1' },
      ],
    });
    const headline = screen.getByTestId('analysis-explain-headline');
    const tactics = screen.getByTestId('analysis-explain-tactics');
    expect(headline.lastElementChild).toBe(tactics);
    // One inline flow: the tactics continue the move's line and the whole headline clamps to two lines.
    expect(headline.textContent).toBe('c3??: missed discovered-attack in 2, allowed fork in 1');
    expect(headline.className).toContain('line-clamp-2');
    // jsdom normalizes the oklch string, so compare against a probe styled the same way.
    const colorOf = (c: string): string => {
      const probe = document.createElement('span');
      probe.style.color = c;
      return probe.style.color;
    };
    const missed = tactics.querySelector<HTMLElement>('[data-orientation="missed"]');
    const allowed = tactics.querySelector<HTMLElement>('[data-orientation="allowed"]');
    expect(missed?.style.color).toBe(colorOf(TAC_MISSED));
    expect(allowed?.style.color).toBe(colorOf(TAC_ALLOWED));
    expect(within(tactics).queryAllByRole('button')).toHaveLength(0);
  });

  it('a facepalm with tactics carries its score in parentheses, then the tactics (no type part)', () => {
    renderBar({
      ...EXPLAIN_BLUNDER,
      san: 'Qf6+',
      facepalmPct: FACEPALM_PCT,
      facepalmBadge: FACEPALM_BADGE,
      tactics: [{ orientation: 'missed', text: 'missed checkmate in 7' }],
    });
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(
      `Qf6+??? (${FACEPALM_PCT}%): missed checkmate in 7`,
    );
    expect(screen.queryByTestId('analysis-explain-kind')).toBeNull();
    const tactic = screen.getByTestId('analysis-explain-tactics').querySelector<HTMLElement>('[data-orientation="missed"]');
    expect(tactic?.style.color).not.toBe('');
  });

  it('the type part follows the tactics, in neutral text, and no kind word', () => {
    renderBar({
      ...EXPLAIN_BLUNDER,
      san: 'Nd7',
      facepalmPct: ORDINARY_BLUNDER_PCT,
      tactics: [
        { orientation: 'missed', text: 'missed hanging-piece in 1' },
        { orientation: 'allowed', text: 'allowed pin in 3' },
      ],
      typeText: 'loses material',
    });
    const headline = screen.getByTestId('analysis-explain-headline');
    expect(headline.textContent).toBe(
      `Nd7?? (${ORDINARY_BLUNDER_PCT}%): missed hanging-piece in 1, allowed pin in 3, loses material`,
    );
    // Last, so a clamped headline cuts the type part, never a tactic.
    expect(headline.lastElementChild?.getAttribute('data-testid')).toBe('analysis-explain-type');
    expect(screen.getByTestId('analysis-explain-type').getAttribute('style')).toBeNull();
    expect(screen.queryByTestId('analysis-explain-kind')).toBeNull();
  });

  it('a facepalm without tactics carries its score in parentheses and reads Facepalm, in neutral text', () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: 'Qf6+', facepalmPct: FACEPALM_PCT, facepalmBadge: FACEPALM_BADGE });
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(`Qf6+??? (${FACEPALM_PCT}%): Facepalm`);
    const score = screen.getByTestId('analysis-explain-facepalm');
    expect(score.getAttribute('style')).toBeNull();
    expect(screen.queryByTestId('analysis-explain-tactics')).toBeNull();
  });

  it('a blunder with a type part carries its score in parentheses after the badge (266 D-17)', () => {
    renderBar({
      ...EXPLAIN_BLUNDER,
      san: 'Qd2',
      facepalmPct: FACEPALM_PCT,
      facepalmBadge: FACEPALM_BADGE,
      typeText: 'loses material',
    });
    // The badge's popover trigger already names the score for a screen reader.
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(
      `Qd2??? (${FACEPALM_PCT}%): loses material`,
    );
    expect(screen.getByTestId('analysis-explain-facepalm').textContent).toBe(` (${FACEPALM_PCT}%)`);
  });

  it('an ordinary blunder without tactics carries its score and reads Blunder', () => {
    renderBar({
      ...EXPLAIN_BLUNDER,
      san: 'Qf6+',
      facepalmPct: ORDINARY_BLUNDER_PCT,
      facepalmBadge: { score: ORDINARY_BLUNDER_SCORE, typeLine: 'allowed_material', byOpponent: false },
    });
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(
      `Qf6+?? (${ORDINARY_BLUNDER_PCT}%): Blunder`,
    );
  });

  it('a blunder one percent below the facepalm cut reads Blunder', () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: 'exd6', facepalmPct: FACEPALM_HIGH_CUTOFF - 1 });
    expect(screen.getByTestId('analysis-explain-kind').textContent).toBe('Blunder');
  });

  it('the badge of a scored blunder opens the facepalm explanation, like the move list', async () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: 'Qf6+', facepalmPct: FACEPALM_PCT, facepalmBadge: FACEPALM_BADGE });
    fireEvent.click(screen.getByTestId('analysis-explain-facepalm-popover'));
    expect(await screen.findByTestId('facepalm-explanation-type')).toBeTruthy();
  });

  it('a blunder without a popover badge keeps the plain glyph', () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: 'Qf6+', facepalmPct: ORDINARY_BLUNDER_PCT });
    expect(screen.queryByTestId('analysis-explain-facepalm-popover')).toBeNull();
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(
      `Qf6+?? (${ORDINARY_BLUNDER_PCT}%): Blunder`,
    );
  });

  it('an ordinary blunder with tactics has no score text', () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: 'Qf6+', tactics: [{ orientation: 'missed', text: 'missed fork in 2' }] });
    expect(screen.queryByTestId('analysis-explain-facepalm')).toBeNull();
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe('Qf6+??: missed fork in 2');
  });

  it('each button opens its line', () => {
    const { onOpenLine } = renderBar(EXPLAIN_BLUNDER);
    fireEvent.click(screen.getByTestId('btn-analysis-explain-best'));
    expect(onOpenLine).toHaveBeenLastCalledWith('missed');
    fireEvent.click(screen.getByTestId('btn-analysis-explain-punish'));
    expect(onOpenLine).toHaveBeenLastCalledWith('allowed');
    expect(track).not.toHaveBeenCalled();
  });

  it('an unusable line disables only its button', () => {
    renderBar({ ...EXPLAIN_BLUNDER, usable: { missed: false, allowed: true } });
    expect((screen.getByTestId('btn-analysis-explain-best') as HTMLButtonElement).disabled).toBe(true);
    expect((screen.getByTestId('btn-analysis-explain-punish') as HTMLButtonElement).disabled).toBe(false);
  });

  it('pending disables both buttons and marks the pending one aria-busy', () => {
    renderBar({ ...EXPLAIN_BLUNDER, pending: 'allowed' });
    const best = screen.getByTestId('btn-analysis-explain-best') as HTMLButtonElement;
    const punish = screen.getByTestId('btn-analysis-explain-punish') as HTMLButtonElement;
    expect(best.disabled && punish.disabled).toBe(true);
    expect(punish.getAttribute('aria-busy')).toBe('true');
    expect(best.getAttribute('aria-busy')).toBeNull();
  });

  it('without a SAN the headline falls back to the severity noun', () => {
    renderBar({ ...EXPLAIN_BLUNDER, san: null, severity: 'mistake' });
    expect(screen.getByTestId('analysis-explain-headline').getAttribute('data-severity')).toBe('mistake');
    expect(screen.getByTestId('analysis-explain-headline-text').textContent).toBe('Mistake');
  });
});

describe('ExplainBar got-it state', () => {
  it('keeps the headline with its tactic text, then the stepper and Got it', () => {
    renderBar({
      ...GOT_IT_MISSED,
      headline: { san: 'c3', severity: 'blunder', tactics: [{ orientation: 'missed', text: 'missed fork in 2' }] },
    });
    const bar = screen.getByTestId('analysis-explain-bar');
    const headline = within(bar).getByTestId('analysis-explain-headline');
    expect(headline.textContent).toBe('c3??: missed fork in 2');
    // Phase 270: the headline row first, the stepper and Done on the button row under it.
    expect(bar.firstElementChild?.contains(headline)).toBe(true);
    expect(within(bar).getByTestId('analysis-explain-buttons').contains(headline)).toBe(false);
    expect(within(bar).getAllByRole('button').map((b) => b.getAttribute('data-testid'))).toEqual([
      'btn-analysis-explain-line-back',
      'btn-analysis-explain-line-forward',
      'btn-analysis-explain-got-it',
    ]);
  });

  it('the got-it headline follows the same rule: score in parentheses, then the tactics', () => {
    renderBar({
      ...GOT_IT_MISSED,
      headline: {
        san: 'Qf6+',
        severity: 'blunder',
        facepalmPct: FACEPALM_PCT,
        facepalmBadge: FACEPALM_BADGE,
        tactics: [{ orientation: 'missed', text: 'missed checkmate in 7' }],
      },
    });
    expect(screen.getByTestId('analysis-explain-headline').textContent).toBe(
      `Qf6+??? (${FACEPALM_PCT}%): missed checkmate in 7`,
    );
  });

  it('without a headline shows only the line stepper and Got it, no line buttons', () => {
    renderBar(GOT_IT_MISSED);
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.getAttribute('data-state')).toBe('got-it');
    expect(bar.getAttribute('data-orientation')).toBe('missed');
    expect(within(bar).queryByTestId('analysis-explain-headline')).toBeNull();
    expect(within(bar).getAllByRole('button').map((b) => b.getAttribute('data-testid'))).toEqual([
      'btn-analysis-explain-line-back',
      'btn-analysis-explain-line-forward',
      'btn-analysis-explain-got-it',
    ]);
  });

  // Owner, 2026-12-06: inside a line the stepper and Done take the line's color, in the
  // same accent-outline style as Best / Punish, so the row tells which line is open.
  it.each([
    ['missed', TAC_MISSED],
    ['allowed', TAC_ALLOWED],
  ] as const)('the stepper and Done are accent-outline buttons in the %s color', (orientation, color) => {
    renderBar({ ...GOT_IT_MISSED, line: { rootNodeId: 5, ply: 2, orientation } });
    for (const testId of [
      'btn-analysis-explain-line-back',
      'btn-analysis-explain-line-forward',
      'btn-analysis-explain-got-it',
    ]) {
      const button = screen.getByTestId(testId);
      expect(button.getAttribute('data-variant')).toBe('accent-outline');
      expect(button.style.getPropertyValue('--btn-accent')).toBe(color);
    }
  });

  it('a Punish line hides Best too', () => {
    renderBar({ ...GOT_IT_MISSED, line: { rootNodeId: 5, ply: 3, orientation: 'allowed' } });
    expect(screen.queryByTestId('btn-analysis-explain-best')).toBeNull();
    expect(screen.queryByTestId('btn-analysis-explain-punish')).toBeNull();
  });

  it('stepper buttons call their handlers and follow canBack/canForward', () => {
    const stepper = makeStepper({ canBack: false });
    renderBar(GOT_IT_MISSED, stepper);
    const back = screen.getByTestId('btn-analysis-explain-line-back') as HTMLButtonElement;
    const forward = screen.getByTestId('btn-analysis-explain-line-forward') as HTMLButtonElement;
    expect(back.disabled).toBe(true);
    expect(back.getAttribute('aria-label')).toBe('Previous move in line');
    fireEvent.click(forward);
    expect(stepper.onForward).toHaveBeenCalledTimes(1);
  });

  it('Got it calls its handler and sends no analytics itself', () => {
    const { onGotIt } = renderBar(GOT_IT_MISSED);
    fireEvent.click(screen.getByTestId('btn-analysis-explain-got-it'));
    expect(onGotIt).toHaveBeenCalledTimes(1);
    expect(track).not.toHaveBeenCalled();
  });

});

describe('ExplainBar button row (Phase 270)', () => {
  /** The bar's direct children: the headline row, then the button row when buttons show. */
  function barRows(): Element[] {
    return Array.from(screen.getByTestId('analysis-explain-bar').children);
  }

  it('stacks the full-width headline row above Best and Punish (D-01)', () => {
    renderBar(EXPLAIN_BLUNDER);
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.className).toContain('flex-col');
    const rows = barRows();
    expect(rows).toHaveLength(2);
    const [headlineRow, buttonRow] = rows;
    expect(headlineRow?.contains(screen.getByTestId('analysis-explain-headline'))).toBe(true);
    expect(within(headlineRow as HTMLElement).queryAllByRole('button')).toHaveLength(0);
    expect(buttonRow?.getAttribute('data-testid')).toBe('analysis-explain-buttons');
    expect(within(buttonRow as HTMLElement).getAllByRole('button').map((b) => b.getAttribute('data-testid'))).toEqual([
      'btn-analysis-explain-best',
      'btn-analysis-explain-punish',
    ]);
  });

  // Phase 276 D-07 (AC-7), revised by the owner on 2026-12-06: the whole button follows the
  // orientation color, the colors of the two arrows the board draws. The accent-outline
  // variant reads `--btn-accent` for text, icon, border and hover tint. Testids are unchanged.
  it('Best is an accent-outline button in the missed color, Punish in the allowed color', () => {
    renderBar(EXPLAIN_BLUNDER);
    const cases = [
      ['btn-analysis-explain-best', 'Best', TAC_MISSED],
      ['btn-analysis-explain-punish', 'Punish', TAC_ALLOWED],
    ] as const;
    for (const [testId, label, color] of cases) {
      const button = screen.getByTestId(testId);
      expect(button.getAttribute('data-variant')).toBe('accent-outline');
      expect(button.textContent).toBe(label);
      expect(button.style.getPropertyValue('--btn-accent')).toBe(color);
      // The variant's classes do the coloring: text, resting border, hover border and fill.
      for (const cls of ['text-(--btn-accent)', 'border-(--btn-accent)/50', 'hover:border-(--btn-accent)', 'hover:bg-(--btn-accent)/15']) {
        expect(button.className).toContain(cls);
      }
      // Icon and label inherit; nothing is colored inline.
      expect(button.querySelector('svg')?.getAttribute('style')).toBeNull();
      expect(button.style.color).toBe('');
      expect(button.style.backgroundColor).toBe('');
    }
    expect(TAC_MISSED).not.toBe(TAC_ALLOWED);
  });

  it('gives Best and Punish equal halves of the row (D-14)', () => {
    renderBar(EXPLAIN_BLUNDER);
    for (const id of ['btn-analysis-explain-best', 'btn-analysis-explain-punish']) {
      expect(screen.getByTestId(id).className).toContain('flex-1');
    }
  });

  it('on a flaw with one unusable line shows both buttons, the unusable one disabled, Best on the left (AC-4)', () => {
    renderBar({ ...EXPLAIN_BLUNDER, usable: { missed: false, allowed: true } });
    const buttons = within(screen.getByTestId('analysis-explain-buttons')).getAllByRole('button') as HTMLButtonElement[];
    expect(buttons.map((b) => [b.getAttribute('data-testid'), b.disabled])).toEqual([
      ['btn-analysis-explain-best', true],
      ['btn-analysis-explain-punish', false],
    ]);
  });

  it('inside a line the button row holds the stepper and Done, under the headline (AC-6)', () => {
    renderBar({
      ...GOT_IT_MISSED,
      headline: { san: 'c3', severity: 'blunder', tactics: [] },
    });
    const rows = barRows();
    expect(rows).toHaveLength(2);
    const buttonRow = rows[1] as HTMLElement;
    expect(buttonRow.getAttribute('data-testid')).toBe('analysis-explain-buttons');
    expect(within(buttonRow).getByTestId('analysis-explain-stepper')).toBeTruthy();
    expect(within(buttonRow).getByTestId('btn-analysis-explain-got-it').className).toContain('flex-1');
  });

  it('inside a line without a headline shows the button row alone', () => {
    renderBar(GOT_IT_MISSED);
    const rows = barRows();
    expect(rows).toHaveLength(1);
    expect(rows[0]?.getAttribute('data-testid')).toBe('analysis-explain-buttons');
  });

  it('a move without lines keeps the one-row strip: no button row (D-13)', () => {
    render(
      <ExplainBar
        state={{ kind: 'hidden' }}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={{ kind: 'quality', san: 'Nf3', quality: 'inaccuracy', facepalm: false }}
      />,
    );
    expect(barRows()).toHaveLength(1);
    expect(screen.queryByTestId('analysis-explain-buttons')).toBeNull();
    expect(screen.getByTestId('analysis-move-info-headline').textContent).toBe('Nf3?!: Inaccuracy');
  });
});

describe('ExplainBar footer row', () => {
  it('is a plain border-t row (the move list card footer in every layout, Phase 267 D-04)', () => {
    renderBar(EXPLAIN_BLUNDER);
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.className).toContain('border-t');
    expect(bar.className).not.toContain('charcoal-texture');
    expect(bar.hasAttribute('data-placement')).toBe(false);
  });
});

describe('ExplainBar move info (no Best / Punish lines)', () => {
  const renderInfo = (moveInfo: MoveInfo) =>
    render(
      <ExplainBar
        state={{ kind: 'hidden' }}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={moveInfo}
      />,
    );

  it('words a gem and a great move vaguely, never the Maia number, and opens the popover', async () => {
    const rarity = { maiaProbability: 0.04, elo: 1614, byOpponent: false };
    renderInfo({ kind: 'quality', san: 'Bxe4', quality: 'gem', facepalm: false, rarity: { tier: 'gem', ...rarity } });
    const headline = screen.getByTestId('analysis-move-info-headline');
    expect(headline.textContent).toBe('Bxe4Gem move: Gem, rarely found at 1614 ELO');
    fireEvent.click(screen.getByTestId('analysis-move-info-gem-popover'));
    // The number lives in the popover only.
    expect(await screen.findByText(/4% chance of being played/)).toBeTruthy();
    cleanup();

    renderInfo({ kind: 'quality', san: 'Nf3', quality: 'great', facepalm: false, rarity: { tier: 'great', ...rarity } });
    expect(screen.getByTestId('analysis-move-info-headline').textContent).toBe('Nf3Great move: Great move, often missed at 1614 ELO');
    expect(screen.getByTestId('analysis-move-info-great-popover')).toBeTruthy();
  });

  it('a gem without detection data keeps the bare label and a plain badge', () => {
    renderInfo({ kind: 'quality', san: 'Bxe4', quality: 'gem', facepalm: false });
    expect(screen.getByTestId('analysis-move-info-headline').textContent).toBe('Bxe4Gem move: Gem');
    expect(screen.queryByTestId('analysis-move-info-gem-popover')).toBeNull();
  });

  it('labels the root in a button-less info row, so ply 0 keeps the strip height', () => {
    renderInfo({ kind: 'start' });
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.dataset.state).toBe('info');
    expect(within(bar).getByTestId('analysis-move-info-start').textContent).toBe('Starting position');
    expect(within(bar).queryByTestId('btn-analysis-explain-best')).toBeNull();
  });

  it('renders nothing when hidden and no move info is passed', () => {
    render(
      <ExplainBar
        state={{ kind: 'hidden' }}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={null}
      />,
    );
    expect(screen.queryByTestId('analysis-explain-bar')).toBeNull();
  });

  it('shows the move, its badge word and no buttons', () => {
    render(
      <ExplainBar
        state={{ kind: 'hidden' }}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={{ kind: 'quality', san: 'Nf3', quality: 'best', facepalm: false }}
      />,
    );
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(bar.dataset.state).toBe('info');
    const headline = within(bar).getByTestId('analysis-move-info-headline');
    expect(headline.dataset.quality).toBe('best');
    expect(headline.textContent).toContain('Nf3');
    expect(headline.textContent).toContain('Best move');
    expect(within(bar).queryByTestId('btn-analysis-explain-best')).toBeNull();
    expect(within(bar).queryByTestId('btn-analysis-explain-punish')).toBeNull();
  });

  it('shows the flaw headline for a flaw move info', () => {
    render(
      <ExplainBar
        state={{ kind: 'hidden' }}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={{
          kind: 'flaw',
          headline: { san: 'Qh5', severity: 'blunder', tactics: [{ orientation: 'allowed', text: 'allowed fork' }] },
        }}
      />,
    );
    const bar = screen.getByTestId('analysis-explain-bar');
    expect(within(bar).getByTestId('analysis-explain-headline').textContent).toContain('allowed fork');
    expect(within(bar).queryByTestId('btn-analysis-explain-best')).toBeNull();
  });

  it('keeps the Best / Punish row when the state offers it, whatever the move info', () => {
    render(
      <ExplainBar
        state={EXPLAIN_BLUNDER}
        onOpenLine={vi.fn()}
        onGotIt={vi.fn()}
        stepper={makeStepper()}
        moveInfo={{ kind: 'quality', san: 'Nf3', quality: 'best', facepalm: false }}
      />,
    );
    expect(screen.getByTestId('analysis-explain-bar').dataset.state).toBe('explain');
    expect(screen.getByTestId('btn-analysis-explain-best')).not.toBeNull();
  });
});
