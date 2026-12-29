// @vitest-environment jsdom
/** SparringBeltDialogHost: belts nobody has celebrated yet show once, on the next Train page (Phase 291 AC-8). */
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { sparringApi } from '@/api/client';
import { playSound } from '@/lib/sounds';
import { SparringBeltDialogHost } from '@/components/train/sparring/belts/SparringBeltDialogHost';
import type { SparringBelt } from '@/types/sparring';

const profile = vi.hoisted(() => ({ data: undefined as unknown }));
vi.mock('@/hooks/useUserProfile', () => ({ useUserProfile: () => profile }));
vi.mock('@/lib/sounds', () => ({ playSound: vi.fn(), unlockAudio: vi.fn(), useMuted: () => false }));
vi.mock('@/lib/confetti', () => ({ fireWinConfetti: vi.fn(), prefersReducedMotion: () => true }));
vi.mock('@/api/client', () => ({ sparringApi: { getBelts: vi.fn(), celebrateBelts: vi.fn() } }));

const belt = (values: Partial<SparringBelt>): SparringBelt => ({
  rung: 1400,
  belt: 'yellow',
  score: 70,
  celebrated: false,
  ...values,
});

function mount(): { unmount: () => void } {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: 30_000 } } }); // As in the app.
  return render(
    <QueryClientProvider client={client}>
      <SparringBeltDialogHost />
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  profile.data = { impersonation: null, is_guest: true };
  vi.mocked(sparringApi.celebrateBelts).mockResolvedValue(undefined);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe('SparringBeltDialogHost', () => {
  it('shows the new belts to a guest too, names the next one per row, and marks what it showed', async () => {
    vi.mocked(sparringApi.getBelts).mockResolvedValue({
      belts: [
        belt({ rung: 800, celebrated: true }),
        belt({}),
        belt({ belt: 'orange' }),
        belt({ rung: 1800, belt: 'black' }),
      ],
    });
    mount();
    expect((await screen.findByTestId('sparring-belt-dialog')).textContent).toContain('You earned 3 belts!');
    expect(screen.queryByTestId('sparring-belt-entry-800-yellow')).toBeNull();
    expect(screen.getByTestId('sparring-belt-entry-1400-yellow').textContent).not.toContain('Next');
    expect(screen.getByTestId('sparring-belt-entry-1400-orange').textContent).toContain('Next: green belt');
    expect(screen.getByTestId('sparring-belt-entry-1800-black').textContent).toContain('strongest bots');

    fireEvent.click(screen.getByTestId('btn-sparring-belt-dialog-close'));
    await waitFor(() => expect(sparringApi.celebrateBelts).toHaveBeenCalledTimes(1));
    expect(vi.mocked(sparringApi.celebrateBelts).mock.calls[0]?.[0]).toEqual([
      { rung: 1400, belt: 'yellow' },
      { rung: 1400, belt: 'orange' },
      { rung: 1800, belt: 'black' },
    ]);
    await waitFor(() => expect(screen.queryByTestId('sparring-belt-dialog')).toBeNull());
    // Read again: a setup that opened in between would keep the list from before the belt.
    await waitFor(() => expect(sparringApi.getBelts).toHaveBeenCalledTimes(2));
  });

  it('plays the koto on Claim', async () => {
    vi.mocked(sparringApi.getBelts).mockResolvedValue({ belts: [belt({})] });
    mount();
    fireEvent.click(await screen.findByTestId('btn-sparring-belt-claim'));
    expect(vi.mocked(playSound).mock.calls).toEqual([['belt']]);
  });

  it('stays closed without new belts and when they cannot be read', async () => {
    vi.mocked(sparringApi.getBelts).mockResolvedValue({ belts: [belt({ celebrated: true })] });
    const { unmount } = mount();
    await waitFor(() => expect(sparringApi.getBelts).toHaveBeenCalledTimes(1));
    expect(screen.queryByTestId('sparring-belt-dialog')).toBeNull();
    unmount();
    vi.mocked(sparringApi.getBelts).mockRejectedValue(new Error('offline'));
    mount();
    await waitFor(() => expect(sparringApi.getBelts).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId('sparring-belt-dialog')).toBeNull();
  });

  it('never opens on top of another dialog, and leaves the belts for the next visit', async () => {
    vi.mocked(sparringApi.getBelts).mockResolvedValue({ belts: [belt({})] });
    const setup = document.createElement('div');
    setup.setAttribute('role', 'dialog');
    setup.dataset.state = 'open';
    document.body.append(setup);
    const { unmount } = mount();
    await waitFor(() => expect(sparringApi.getBelts).toHaveBeenCalled());
    await act(async () => {});
    expect(screen.queryByTestId('sparring-belt-dialog')).toBeNull();
    setup.remove();
    expect(sparringApi.celebrateBelts).not.toHaveBeenCalled();
    unmount();
    mount();
    expect(await screen.findByTestId('sparring-belt-dialog')).not.toBeNull();
  });

  it('does not use up the celebration while an admin impersonates the player', async () => {
    profile.data = { impersonation: { admin_id: 1 }, is_guest: false };
    mount();
    await Promise.resolve();
    expect(sparringApi.getBelts).not.toHaveBeenCalled();
  });
});
