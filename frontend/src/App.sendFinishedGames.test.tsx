// @vitest-environment jsdom
/**
 * A finished bot game that could not be stored when it ended goes out from any signed-in page. It used
 * to wait for the next visit to Train or Bots: after a deploy's 502 the player opened the analysis
 * board, and the game never reached the Library.
 */
import { cleanup, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import App from '@/App';
import { enqueuePendingStore, listPendingStore } from '@/lib/botPendingStore';
import type { UserProfile } from '@/types/users';

const EMAIL = 'player@example.com';
const PROFILE: Partial<UserProfile> = { email: EMAIL, is_guest: false, is_superuser: false, impersonation: null };
const storeGame = vi.hoisted(() => vi.fn(async (request: { game_uuid: string }) => ({ game_id: request.game_uuid.length, created: true })));

vi.mock('@/pages/Analysis', () => ({ default: () => <div data-testid="analysis-stub" /> }));
vi.mock('@/hooks/useUserProfile', async (importOriginal) => ({
  ...(await importOriginal<typeof import('@/hooks/useUserProfile')>()),
  useUserProfile: () => ({ data: PROFILE, isLoading: false, isError: false }),
}));
vi.mock('@/api/client', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/api/client')>();
  // Every other request of the shell stays pending.
  actual.apiClient.defaults.adapter = () => new Promise(() => {});
  return { ...actual, botsApi: { ...actual.botsApi, storeGame } };
});
vi.stubGlobal(
  'matchMedia',
  vi.fn((media: string) => ({ matches: false, media, addEventListener: vi.fn(), removeEventListener: vi.fn() })),
);

afterEach(() => {
  cleanup();
  localStorage.clear();
});

it('sends the queued game from the analysis page', async () => {
  localStorage.setItem('auth_token', 'token');
  enqueuePendingStore(EMAIL, {
    gameUuid: 'uuid-1',
    pgn: '1. e4 e5 *',
    settings: { userColor: 'black', botElo: 1200, blend: 0, baseSeconds: 600, incrementSeconds: 5 },
    enqueuedAt: 1,
  });
  window.history.pushState(null, '', '/analysis?line=e2e4');
  render(<App />);
  await screen.findByTestId('analysis-stub');
  await waitFor(() => expect(listPendingStore(EMAIL)).toEqual([]));
  expect(storeGame.mock.calls.map(([request]) => request.game_uuid)).toEqual(['uuid-1']);
});
