// @vitest-environment jsdom
/**
 * TrainFlawFixedBanner.test.tsx — the "Flaw fixed!" mastery banner and its FEN
 * degradation — a malformed or empty FEN must never suppress the
 * celebration text, only the position thumbnail.
 */
import { afterEach, describe, expect, it, vi } from 'vitest';
import { cleanup, render, screen } from '@testing-library/react';
import { TrainFlawFixedBanner } from '@/components/train/TrainFlawFixedBanner';

const VALID_FEN = 'rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1';

describe('TrainFlawFixedBanner', () => {
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  it('a valid FEN renders the heading, subline, and the thumbnail', () => {
    render(<TrainFlawFixedBanner fen={VALID_FEN} />);
    expect(screen.getByText('Flaw fixed!')).not.toBeNull();
    expect(screen.getByText("You've mastered this position.")).not.toBeNull();
    expect(screen.getByTestId('train-flaw-fixed-thumb')).not.toBeNull();
  });

  it('an empty-string FEN renders the heading and subline and omits the thumbnail', () => {
    render(<TrainFlawFixedBanner fen="" />);
    expect(screen.getByText('Flaw fixed!')).not.toBeNull();
    expect(screen.getByText("You've mastered this position.")).not.toBeNull();
    expect(screen.queryByTestId('train-flaw-fixed-thumb')).toBeNull();
  });

  it('a syntactically invalid FEN renders the heading and subline and omits the thumbnail', () => {
    render(<TrainFlawFixedBanner fen="not-a-real-fen" />);
    expect(screen.getByText('Flaw fixed!')).not.toBeNull();
    expect(screen.getByText("You've mastered this position.")).not.toBeNull();
    expect(screen.queryByTestId('train-flaw-fixed-thumb')).toBeNull();
  });

  it('desktop omits the thumbnail: the board beside the reveal already shows the game', () => {
    // jsdom has no matchMedia, which reads as a phone; stub it to match every query (desktop).
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: true,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
    }));
    render(<TrainFlawFixedBanner fen={VALID_FEN} />);
    expect(screen.getByText('Flaw fixed!')).not.toBeNull();
    expect(screen.queryByTestId('train-flaw-fixed-thumb')).toBeNull();
  });
});
