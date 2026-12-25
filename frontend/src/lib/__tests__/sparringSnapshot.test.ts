// @vitest-environment jsdom
import { beforeEach, describe, expect, it, vi } from 'vitest';
import * as Sentry from '@sentry/react';
import { readSnapshot, writeSnapshot } from '@/lib/botGameSnapshot';
import type { BotGameSnapshot } from '@/lib/botGameSnapshot';
import { INITIAL_ROUTINE } from '@/lib/sparringRoutine';
import {
  clearResumableGame,
  clearSparringSnapshot,
  hasOpenSparringGame,
  readResumableGame,
  sparringSnapshotOwner,
  updateSparringSnapshot,
  writeSparringSnapshot,
} from '@/lib/sparringSnapshot';
import type { SparringSnapshot } from '@/lib/sparringSnapshot';

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));

const OWNER = 'someone@example.com';
const GAME: BotGameSnapshot = {
  version: 1,
  savedAt: 1_766_570_400_000,
  gameUuid: 'uuid-1',
  pgn: '1. e4 {[%clk 0:10:00]} e5 {[%clk 0:10:00]} *',
  whiteClockMs: 600_000,
  blackClockMs: 600_000,
  settings: { botElo: 1500, blend: 1, baseSeconds: 600, incrementSeconds: 0, userColor: 'white' },
  movesSinceLastDecline: 0,
  hasLeftBook: false,
  hasFiredLowTime: false,
};
const SPARRING: Omit<SparringSnapshot, 'version'> = {
  gameUuid: 'uuid-1',
  config: { threat: true, critical: false, blunder: true, liveFeedback: false },
  routine: { ...INITIAL_ROUTINE, points: { scored: 5, possible: 8 }, banked: 'decided' },
  outbox: [
    {
      moves: ['e2e4'],
      move: 'e7e5',
      guessed_critical: null,
      gave_up: false,
      answer: null,
      taken_back: ['d7d5'],
      answer_ms: null,
      guess_ms: null,
      move_ms: 4_000,
    },
  ],
};

describe('sparringSnapshot', () => {
  beforeEach(() => {
    localStorage.clear();
    vi.mocked(Sentry.captureException).mockClear();
  });

  it('brings back the settings, the points, the bank and the unsent moves with the game', () => {
    writeSnapshot(sparringSnapshotOwner(OWNER), GAME);
    writeSparringSnapshot(OWNER, SPARRING);
    const found = readResumableGame(OWNER);
    expect(found?.game.gameUuid).toBe('uuid-1');
    expect(found?.sparring).toMatchObject(SPARRING);
  });

  it('leaves a regular bot game of the same player alone', () => {
    writeSnapshot(OWNER, { ...GAME, gameUuid: 'regular' });
    writeSnapshot(sparringSnapshotOwner(OWNER), GAME);
    writeSparringSnapshot(OWNER, SPARRING);
    clearResumableGame(OWNER);
    expect(readResumableGame(OWNER)).toBeNull();
    expect(readSnapshot(OWNER)?.gameUuid).toBe('regular');
  });

  it('drops halves that belong to different games', () => {
    writeSnapshot(sparringSnapshotOwner(OWNER), { ...GAME, gameUuid: 'other' });
    writeSparringSnapshot(OWNER, SPARRING);
    expect(readResumableGame(OWNER)).toBeNull();
    expect(readSnapshot(sparringSnapshotOwner(OWNER))).toBeNull();
  });

  it('an answer that arrives after the end or in a later game changes nothing', () => {
    const late = { ...SPARRING, outbox: [] };
    writeSparringSnapshot(OWNER, SPARRING);
    clearSparringSnapshot(OWNER);
    updateSparringSnapshot(OWNER, late);
    expect(hasOpenSparringGame(OWNER)).toBe(false);

    writeSnapshot(sparringSnapshotOwner(OWNER), { ...GAME, gameUuid: 'uuid-2' });
    writeSparringSnapshot(OWNER, { ...SPARRING, gameUuid: 'uuid-2' });
    updateSparringSnapshot(OWNER, late);
    expect(readResumableGame(OWNER)?.sparring.outbox).toHaveLength(1);
    updateSparringSnapshot(OWNER, { ...late, gameUuid: 'uuid-2' });
    expect(readResumableGame(OWNER)?.sparring.outbox).toHaveLength(0);
  });

  it('drops a broken routine once, with a report', () => {
    writeSnapshot(sparringSnapshotOwner(OWNER), GAME);
    localStorage.setItem('flawchess_sparring_game:' + OWNER, '{"version":2,"gameUuid":3}');
    expect(readResumableGame(OWNER)).toBeNull();
    expect(readResumableGame(OWNER)).toBeNull();
    expect(Sentry.captureException).toHaveBeenCalledTimes(1);
  });
});
