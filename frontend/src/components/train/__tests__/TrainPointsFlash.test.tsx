// @vitest-environment jsdom
import { act, cleanup, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  TRAIN_POINTS_LAND_MS,
  TrainPointsFlash,
  TrainSessionScore,
} from '@/components/train/TrainPointsFlash';
import type { TrainPointsFlashState, TrainPointsPace } from '@/components/train/TrainPointsFlash';
import { COIN_INTERVAL_MS } from '@/components/train/pointsFlight';
import { POINTS_FLIGHT_LAND_MS } from '@/lib/blunderCheckDrill';
import { TRAIN_POINTS_NEUTRAL_BG, ZONE_SUCCESS } from '@/lib/theme';

// With motion, so the gain measures a flight.
vi.mock('@/lib/confetti', async () => {
  const actual = await vi.importActual<typeof import('@/lib/confetti')>('@/lib/confetti');
  return { ...actual, prefersReducedMotion: () => false };
});

const playSound = vi.hoisted(() => vi.fn());
vi.mock('@/lib/sounds', async () => {
  const actual = await vi.importActual<typeof import('@/lib/sounds')>('@/lib/sounds');
  return { ...actual, playSound };
});

async function advance(ms: number): Promise<void> {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms);
  });
}

function coins(): number {
  return playSound.mock.calls.filter(([event]) => event === 'coin').length;
}

function scoreText(): string | null {
  return screen.getByTestId('train-session-score').textContent;
}

/** A badge over a board, with the session score it flies into. */
function Stage({
  score,
  flash,
  pace,
}: {
  score: number;
  flash: TrainPointsFlashState | null;
  pace?: TrainPointsPace;
}) {
  return (
    <>
      <TrainSessionScore
        score={score}
        landing={flash !== null && flash.points > 0 ? flash : null}
        pace={pace}
      />
      <div style={{ position: 'relative' }}>
        {flash !== null && <TrainPointsFlash key={flash.id} points={flash.points} pace={pace} />}
      </div>
    </>
  );
}

describe('TrainPointsFlash + TrainSessionScore', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    playSound.mockClear();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('holds the points back until the badge lands, then adds them up with one coin per point', async () => {
    const { rerender } = render(<Stage score={4} flash={null} />);
    expect(scoreText()).toBe('4 pts');

    rerender(<Stage score={6} flash={{ points: 2, id: 1 }} />);
    expect(screen.getByTestId('train-points-flash').textContent).toBe('+2');
    expect(scoreText()).toBe('4 pts');
    await advance(TRAIN_POINTS_LAND_MS - 1);
    expect(scoreText()).toBe('4 pts');
    expect(coins()).toBe(0);

    await advance(1 + COIN_INTERVAL_MS);
    expect(scoreText()).toBe('6 pts');
    expect(coins()).toBe(2);
    expect(screen.getByTestId('train-session-score-amount').className).toContain(
      'animate-train-score-land',
    );
  });

  // The flight itself needs layout, which jsdom lacks (offsetParent is null, so the badge
  // falls back to the pop in place); it is checked in the browser.
  it('a gain is the tier color; a 0 is a gray "+0" that pops in place, with no coin', async () => {
    const { rerender } = render(<Stage score={3} flash={{ points: 3, id: 1 }} />);
    expect(screen.getByTestId('train-points-flash').style.backgroundColor).toBe(toRgb(ZONE_SUCCESS));

    rerender(<Stage score={3} flash={{ points: 0, id: 2 }} />);
    const zero = screen.getByTestId('train-points-flash');
    expect(zero.textContent).toBe('+0');
    expect(zero.style.backgroundColor).toBe(toRgb(TRAIN_POINTS_NEUTRAL_BG));
    expect(zero.className).toContain('animate-train-points-pop');
    await advance(TRAIN_POINTS_LAND_MS + 3 * COIN_INTERVAL_MS);
    expect(scoreText()).toBe('3 pts');
    expect(coins()).toBe(0);
  });

  it('Next before the landing shows the full score at once and drops no coins', async () => {
    const { rerender } = render(<Stage score={3} flash={{ points: 3, id: 1 }} />);
    expect(scoreText()).toBe('0 pts');
    rerender(<Stage score={3} flash={null} />);
    expect(scoreText()).toBe('3 pts');
    await advance(TRAIN_POINTS_LAND_MS + 3 * COIN_INTERVAL_MS);
    expect(coins()).toBe(0);
  });
});

describe('blunder-check pace', () => {
  beforeEach(() => {
    vi.useFakeTimers();
    playSound.mockClear();
  });
  afterEach(() => {
    cleanup();
    vi.useRealTimers();
  });

  it('lands at the drill\'s faster landing time, with one coin per point', async () => {
    const { rerender } = render(<Stage score={4} flash={null} pace="blunder-check" />);
    rerender(<Stage score={6} flash={{ points: 2, id: '7:0:3' }} pace="blunder-check" />);
    expect(scoreText()).toBe('4 pts');
    await advance(POINTS_FLIGHT_LAND_MS - 1);
    expect(scoreText()).toBe('4 pts');
    await advance(1 + COIN_INTERVAL_MS);
    expect(scoreText()).toBe('6 pts');
    expect(coins()).toBe(2);
  });

  it('every gain is green (a 1-point Good call is no partial score), a 0 is gray', () => {
    const { rerender } = render(<Stage score={1} flash={{ points: 1, id: 'a' }} pace="blunder-check" />);
    expect(screen.getByTestId('train-points-flash').style.backgroundColor).toBe(toRgb(ZONE_SUCCESS));
    rerender(<Stage score={1} flash={{ points: 0, id: 'b' }} pace="blunder-check" />);
    const zero = screen.getByTestId('train-points-flash');
    expect(zero.style.backgroundColor).toBe(toRgb(TRAIN_POINTS_NEUTRAL_BG));
    expect(zero.className).toContain('animate-blunder-check-points-pop');
  });

  it('a landing rebuilt on every render (same id) keeps its timer and lands once', async () => {
    const { rerender } = render(<Stage score={5} flash={{ points: 1, id: 'x' }} pace="blunder-check" />);
    await advance(POINTS_FLIGHT_LAND_MS / 2);
    rerender(<Stage score={5} flash={{ points: 1, id: 'x' }} pace="blunder-check" />);
    await advance(POINTS_FLIGHT_LAND_MS / 2 + 1);
    expect(scoreText()).toBe('5 pts');
    expect(coins()).toBe(1);
  });
});

/** jsdom reports an inline color as it was set; this keeps the comparison honest either way. */
function toRgb(color: string): string {
  const probe = document.createElement('div');
  probe.style.backgroundColor = color;
  return probe.style.backgroundColor;
}
