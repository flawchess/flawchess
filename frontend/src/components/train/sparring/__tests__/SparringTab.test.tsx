// @vitest-environment jsdom
/**
 * SparringTab: a visit never starts a game by itself; the rules come once, the setup's Start sends
 * exactly the chosen settings, a refusal says why, and a game on this device comes back.
 * The game screen has its own test, so it is a stub here.
 */
import type { ReactElement } from 'react';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AxiosError, AxiosHeaders } from 'axios';
import { MemoryRouter } from 'react-router';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { botsApi, sparringApi, trainApi } from '@/api/client';
import {
  PHASE_251_PROGRESS_FIELDS,
  SPARRING_MODE,
} from '@/components/train/__tests__/trainProgressFixtures';
import type { SparringGameProps } from '@/components/train/sparring/SparringGame';
import { SparringTab } from '@/components/train/sparring/SparringTab';
import { TooltipProvider } from '@/components/ui/tooltip';
import type { ResumableSparringGame } from '@/lib/sparringSnapshot';
import type { TrainProgressResponse, TrainSparringModeProgress } from '@/types/train';
import type { UserProfile } from '@/types/users';

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));
const trackFeature = vi.hoisted(() => vi.fn());
vi.mock('@/lib/analytics', async (original) => ({
  ...(await original<typeof import('@/lib/analytics')>()),
  trackFeature,
}));
vi.mock('@/lib/sounds', () => ({ playSound: vi.fn(), unlockAudio: vi.fn() }));
vi.mock('@/api/client', () => ({
  sparringApi: { startGame: vi.fn() },
  trainApi: { getProgress: vi.fn() },
  botsApi: { getPersonaWins: vi.fn() },
}));
const resumable = vi.hoisted(() => ({ game: null as unknown }));
vi.mock('@/lib/sparringSnapshot', async (original) => ({
  ...(await original<typeof import('@/lib/sparringSnapshot')>()),
  readResumableGame: () => resumable.game,
}));
const shown = vi.hoisted(() => ({ game: null as unknown }));
vi.mock('@/components/train/sparring/SparringGame', () => ({
  SparringGame: (props: SparringGameProps): ReactElement => {
    shown.game = props;
    return (
      <div data-testid="game-stub">
        <button type="button" data-testid="stub-again" onClick={props.onPlayAgain} />
        <button type="button" data-testid="stub-discard" onClick={props.onDiscard} />
      </div>
    );
  },
}));

const OWNER = 'trainer@example.com';
const PROFILE = { email: OWNER, lichess_username: 'trainer' } as unknown as UserProfile;
const GAME = { game_uuid: 'x', day: {}, counts_points: true, counts_score: true, not_ranked: null };

function progress(mode: Partial<TrainSparringModeProgress>): TrainProgressResponse {
  return {
    ...PHASE_251_PROGRESS_FIELDS,
    modes: { ...PHASE_251_PROGRESS_FIELDS.modes, sparring: { ...SPARRING_MODE, first_session_done: true, ...mode } },
  } as TrainProgressResponse;
}

function conflict(detail: string): AxiosError {
  const config = { headers: new AxiosHeaders() };
  return new AxiosError('refused', undefined, config, undefined, {
    status: 409,
    statusText: '',
    headers: {},
    config,
    data: { detail },
  });
}

async function mount(mode: Partial<TrainSparringModeProgress> = {}, profile: UserProfile = PROFILE) {
  vi.mocked(trainApi.getProgress).mockResolvedValue(progress(mode));
  const spies = { onViewChange: vi.fn(), onExit: vi.fn(), onStarted: vi.fn() };
  const client = new QueryClient({ defaultOptions: { queries: { retry: false }, mutations: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <TooltipProvider>
        <MemoryRouter>
          <SparringTab profile={profile} {...spies} />
        </MemoryRouter>
      </TooltipProvider>
    </QueryClientProvider>,
  );
  await waitFor(() => expect(screen.queryByTestId('sparring-loading')).toBeNull());
  return spies;
}

async function click(testId: string): Promise<void> {
  await act(async () => {
    fireEvent.click(screen.getByTestId(testId));
  });
}

beforeEach(() => {
  resumable.game = null;
  shown.game = null;
  vi.mocked(botsApi.getPersonaWins).mockResolvedValue({} as never);
  vi.mocked(sparringApi.startGame).mockResolvedValue(GAME as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
  localStorage.clear();
});

describe('SparringTab: the game', () => {
  it.each([
    { count: 0, hasGames: false },
    { count: 12, hasGames: true },
  ])('is told whether the player has imported games ($count)', async ({ count, hasGames }) => {
    await mount({}, { ...PROFILE, chess_com_game_count: count, lichess_game_count: 0 });
    await click('bots-persona-card-wall-1200');
    await click('btn-sparring-start');
    await screen.findByTestId('game-stub');
    expect((shown.game as SparringGameProps).hasGames).toBe(hasGames);
  });
});

describe('SparringTab: the leaderboards and the player’s rating', () => {
  const isMuted = (persona: string): boolean =>
    /too weak/.test(screen.getByTestId(`bots-persona-card-${persona}`).getAttribute('aria-label') ?? '');

  it('names the rating, mutes the bots that are too weak, and starts a game against them all the same', async () => {
    await mount({}, { ...PROFILE, sparring_rating: 2000 });
    expect(screen.getByTestId('sparring-setup-copy').textContent).toContain('~2000');
    expect(screen.getByTestId('sparring-rating-info')).not.toBeNull();
    expect([isMuted('wall-800'), isMuted('wall-1800')]).toEqual([true, false]);

    await click('bots-persona-card-wall-1800');
    expect(screen.getByTestId('sparring-setup-checks').textContent).toContain('Score % board');
    expect(screen.queryByTestId('sparring-setup-too-weak')).toBeNull();
    fireEvent.keyDown(screen.getByTestId('sparring-setup-dialog'), { key: 'Escape' });
    await click('bots-persona-card-wall-800');
    expect(screen.getByTestId('sparring-setup-too-weak').textContent).toContain('Too weak for the leaderboards.');
    // Not "All three count for the Score % board", which is wrong for this bot.
    expect(screen.getByTestId('sparring-setup-checks').textContent).not.toContain('Score % board');
    await click('btn-sparring-start');
    expect(vi.mocked(sparringApi.startGame).mock.calls[0]?.[0].persona_id).toBe('wall-800');
    expect((shown.game as SparringGameProps).playerRating).toBe(2000);
  });

  it('without a rating mutes no bot and says that no game counts', async () => {
    await mount({}, { ...PROFILE, sparring_rating: null, chess_com_game_count: 0, lichess_game_count: 0 });
    expect([isMuted('wall-800'), isMuted('wall-1800')]).toEqual([false, false]);
    expect(screen.getByTestId('sparring-setup-copy').textContent).toMatch(/import your games/);
    expect(screen.queryByTestId('sparring-rating-info')).toBeNull();
    await click('bots-persona-card-wall-1800');
    expect(screen.getByTestId('sparring-setup-checks').textContent).toContain('No leaderboards without a rating.');
  });
});

describe('SparringTab: a start without an answer', () => {
  const uuids = (): (string | undefined)[] =>
    vi.mocked(sparringApi.startGame).mock.calls.map(([request]) => request.game_uuid);
  const colors = (): (string | undefined)[] =>
    vi.mocked(sparringApi.startGame).mock.calls.map(([request]) => request.user_color);

  it('is tried again as the same game: the server may have opened it', async () => {
    vi.spyOn(Math, 'random').mockReturnValueOnce(0.1).mockReturnValueOnce(0.9);
    vi.mocked(sparringApi.startGame).mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'));
    await mount();
    await click('bots-persona-card-wall-1200');
    await click('btn-sparring-start');
    await click('btn-sparring-start');
    expect(uuids()).toHaveLength(2);
    expect(uuids()[1]).toBe(uuids()[0]);
    expect(colors()[1]).toBe(colors()[0]);
    expect((shown.game as SparringGameProps).settings.userColor).toBe(colors()[0]);
  });

  it('is a new game with other settings, and after a refusal', async () => {
    vi.mocked(sparringApi.startGame)
      .mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'))
      .mockRejectedValueOnce(new AxiosError('timeout', 'ECONNABORTED'));
    await mount();
    await click('bots-persona-card-wall-1200');
    await click('btn-sparring-start');
    await click('sparring-tc-15-10');
    await click('btn-sparring-start');
    expect(new Set(uuids()).size).toBe(2);
  });
});

describe('SparringTab', () => {
  it('shows the setup, starts nothing by itself, and Start sends the chosen settings', async () => {
    const { onStarted, onViewChange } = await mount();
    expect(onViewChange).toHaveBeenLastCalledWith('setup');
    expect(sparringApi.startGame).not.toHaveBeenCalled();

    await click('bots-persona-card-wall-1200');
    await click('sparring-color-black');
    await click('sparring-tc-15-10');
    await click('sparring-check-critical');
    await click('switch-sparring-live-feedback');
    expect(trackFeature.mock.calls.slice(-2)).toEqual([
      ['toggle', { target: 'sparring-check-critical', value: 'off' }],
      ['toggle', { target: 'sparring-live-feedback', value: 'off' }],
    ]);
    await click('btn-sparring-start');

    const request = vi.mocked(sparringApi.startGame).mock.calls[0]?.[0];
    expect(request).toMatchObject({
      user_color: 'black',
      persona_id: 'wall-1200',
      tc_preset: '900+10',
      check_threat: true,
      check_critical: false,
      check_blunder: true,
      live_feedback: false,
    });
    const game = shown.game as SparringGameProps;
    expect(game.gameUuid).toBe(request?.game_uuid);
    expect(game.settings).toMatchObject({ userColor: 'black', baseSeconds: 900, incrementSeconds: 10, personaId: 'wall-1200' });
    expect(game.config).toEqual({ threat: true, critical: false, blunder: true, liveFeedback: false });
    expect(game.resume).toBeNull();
    expect(onStarted).toHaveBeenCalledTimes(1);
    expect(onViewChange).toHaveBeenLastCalledWith('game');
  });

  it('passes the sampling temperature of a bottom-row bot', async () => {
    await mount();
    await click('bots-persona-card-wall-600');
    await click('btn-sparring-start');
    const game = shown.game as SparringGameProps;
    expect(game.settings).toMatchObject({ personaId: 'wall-600', samplingTemperature: 1.5 });
  });

  it('offers no blitz, keeps the last check on, and remembers the last setup', async () => {
    await mount();
    await click('bots-persona-card-wall-1200');
    expect(screen.queryByTestId('sparring-tc-5-0')).toBeNull();
    await click('sparring-check-threat');
    await click('sparring-check-critical');
    await click('sparring-check-blunder');
    expect(screen.getByTestId('sparring-check-blunder').getAttribute('aria-pressed')).toBe('true');
    await click('btn-sparring-start');
    await click('stub-again');
    await click('bots-persona-card-grinder-1600');
    expect(screen.getByTestId('sparring-check-threat').getAttribute('aria-pressed')).toBe('false');
  });

  it('shows the rules before the first game only', async () => {
    const { onViewChange } = await mount({ first_session_done: false });
    expect(onViewChange).toHaveBeenLastCalledWith('rules');
    expect(screen.queryByTestId('sparring-setup')).toBeNull();
  });

  it.each([
    [{ slots_used: 1 }, /all your Sparring for today/],
    [{ size: 0, state: 'off' }, /switched off/],
  ] as const)('says why no game can start: %o', async (mode, copy) => {
    await mount(mode);
    expect(screen.getByTestId('sparring-setup-copy').textContent).toMatch(copy);
    expect(screen.queryByTestId('bots-persona-card-wall-1200')).toBeNull();
  });

  it('a refusal of the server replaces a stale card, any other failure can be tried again', async () => {
    vi.mocked(sparringApi.startGame).mockRejectedValueOnce(new AxiosError('Network Error', 'ERR_NETWORK'));
    await mount();
    await click('bots-persona-card-wall-1200');
    await click('btn-sparring-start');
    const error = await screen.findByTestId('sparring-start-error');
    expect(error.textContent).toContain('Failed to start the game');

    vi.mocked(sparringApi.startGame).mockRejectedValueOnce(conflict('daily_limit'));
    await click('btn-sparring-start');
    await waitFor(() => expect(screen.queryByTestId('sparring-setup-dialog')).toBeNull());
    expect(screen.getByTestId('sparring-setup-copy').textContent).toMatch(/for today/);
    expect(screen.queryByTestId('game-stub')).toBeNull();
  });

  it('brings back the game of this device, and discarding it leads to the setup', async () => {
    const settings = { userColor: 'white', personaId: 'wall-1200' };
    const resume = {
      game: { gameUuid: 'uuid-9', settings },
      sparring: { gameUuid: 'uuid-9', config: { threat: true, critical: true, blunder: true, liveFeedback: true } },
    } as unknown as ResumableSparringGame;
    resumable.game = resume;
    // Its slot is used, which must not get in the way of the resume.
    const { onViewChange } = await mount({ size: 2, state: 'in_progress', slots_used: 1 });
    expect(shown.game).toMatchObject({ gameUuid: 'uuid-9', settings, resume });
    expect(sparringApi.startGame).not.toHaveBeenCalled();
    expect(onViewChange).toHaveBeenLastCalledWith('game');
    await click('stub-discard');
    expect(screen.getByTestId('sparring-setup')).not.toBeNull();
  });
});
