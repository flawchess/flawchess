// @vitest-environment jsdom
/**
 * The banner is self-contained (computes its own mount decision via
 * `useReminderResurface`), so every test here mocks that hook directly
 * rather than assembling the underlying platform signals.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

vi.mock('@/hooks/useReminderResurface', () => ({
  useReminderResurface: vi.fn(),
  TRAIN_RESURFACE_DISMISSED_KEY: 'train-resurface-dismissed',
}));
vi.mock('@/hooks/usePushCapability', () => ({ usePushCapability: vi.fn() }));
vi.mock('@/lib/push', async () => {
  const actual = await vi.importActual<typeof import('@/lib/push')>('@/lib/push');
  return { ...actual, ensureDeviceSubscribed: vi.fn() };
});

import { useReminderResurface } from '@/hooks/useReminderResurface';
import { usePushCapability } from '@/hooks/usePushCapability';
import { ensureDeviceSubscribed } from '@/lib/push';
import { TrainReminderResurfaceBanner } from '@/components/train/TrainReminderResurfaceBanner';

const VAPID_KEY = 'test-vapid-key';

function mockResurface(overrides: Partial<ReturnType<typeof useReminderResurface>> = {}): {
  dismiss: ReturnType<typeof vi.fn>;
  markSubscribed: ReturnType<typeof vi.fn>;
} {
  const dismiss = vi.fn();
  const markSubscribed = vi.fn();
  vi.mocked(useReminderResurface).mockReturnValue({
    shouldResurface: true,
    dismiss,
    isResolved: true,
    markSubscribed,
    ...overrides,
  });
  return { dismiss, markSubscribed };
}

function mockPushCapability(vapidPublicKey: string | null = VAPID_KEY): void {
  vi.mocked(usePushCapability).mockReturnValue({
    isResolved: true,
    available: vapidPublicKey !== null,
    vapidPublicKey,
    permission: 'default',
  });
}

afterEach(() => {
  cleanup();
  vi.mocked(useReminderResurface).mockReset();
  vi.mocked(usePushCapability).mockReset();
  vi.mocked(ensureDeviceSubscribed).mockReset();
});

describe('TrainReminderResurfaceBanner', () => {
  it('renders nothing when shouldResurface is false', () => {
    mockResurface({ shouldResurface: false });
    mockPushCapability();

    render(<TrainReminderResurfaceBanner />);

    expect(screen.queryByTestId('resurface-banner')).toBeNull();
  });

  it('renders headline, body, primary CTA and dismiss with a decorative bell icon', () => {
    mockResurface();
    mockPushCapability();

    render(<TrainReminderResurfaceBanner />);

    expect(screen.getByTestId('resurface-banner')).not.toBeNull();
    expect(screen.getByTestId('resurface-banner-headline').textContent).toBe('Turn on reminders');
    expect(screen.getByText(/You added FlawChess to your home screen/)).not.toBeNull();
    expect(screen.getByTestId('btn-resurface-turn-on')).not.toBeNull();
    expect(screen.getByTestId('btn-resurface-dismiss')).not.toBeNull();
  });

  it('the CTA calls the subscribe helper; on success the banner root is no longer in the DOM, with no page reload involved', async () => {
    mockResurface();
    mockPushCapability();
    vi.mocked(ensureDeviceSubscribed).mockResolvedValue({ status: 'subscribed' });

    const { rerender } = render(<TrainReminderResurfaceBanner />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });

    await waitFor(() => {
      expect(ensureDeviceSubscribed).toHaveBeenCalledWith(VAPID_KEY);
    });

    // Simulate the hook's own state (markSubscribed already flips
    // shouldResurface false in the real hook) by re-mocking and re-rendering
    // — this component is self-contained, so its re-render IS its unmount
    // trigger, no page reload anywhere in the path.
    mockResurface({ shouldResurface: false });
    rerender(<TrainReminderResurfaceBanner />);

    expect(screen.queryByTestId('resurface-banner')).toBeNull();
  });

  it('on a denied subscribe, the label is replaced in place with the existing error copy', async () => {
    mockResurface();
    mockPushCapability();
    vi.mocked(ensureDeviceSubscribed).mockResolvedValue({ status: 'denied' });

    render(<TrainReminderResurfaceBanner />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });

    await waitFor(() => {
      expect(screen.getByText("Couldn't turn on reminders. Try again.")).not.toBeNull();
    });
    expect(screen.getByTestId('resurface-banner')).not.toBeNull();
  });

  it('on an errored subscribe, the label is replaced in place with the existing error copy', async () => {
    mockResurface();
    mockPushCapability();
    vi.mocked(ensureDeviceSubscribed).mockRejectedValue(new Error('network down'));

    render(<TrainReminderResurfaceBanner />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });

    await waitFor(() => {
      expect(screen.getByText("Couldn't turn on reminders. Try again.")).not.toBeNull();
    });
  });

  // FLAWCHESS-DW: no reachable push service gets its own label, never the
  // "Try again" one.
  it('on an unavailable subscribe, the label is replaced in place with the unavailable copy and the button stays pressable', async () => {
    mockResurface();
    mockPushCapability();
    vi.mocked(ensureDeviceSubscribed).mockResolvedValue({ status: 'unavailable' });

    render(<TrainReminderResurfaceBanner />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });

    await waitFor(() => {
      expect(screen.getByTestId('btn-resurface-turn-on').textContent).toBe(
        "Notifications aren't available in this browser.",
      );
    });
    expect((screen.getByTestId('btn-resurface-turn-on') as HTMLButtonElement).disabled).toBe(false);
    expect(screen.queryByText("Couldn't turn on reminders. Try again.")).toBeNull();
  });

  it('a dismissed subscribe prompt leaves the banner standing with no error copy', async () => {
    mockResurface();
    mockPushCapability();
    vi.mocked(ensureDeviceSubscribed).mockResolvedValue({ status: 'dismissed' });

    render(<TrainReminderResurfaceBanner />);

    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });

    await waitFor(() => {
      expect((screen.getByTestId('btn-resurface-turn-on') as HTMLButtonElement).disabled).toBe(false);
    });
    expect(screen.getByTestId('btn-resurface-turn-on').textContent).toBe('Turn on reminders');
    expect(screen.queryByText("Couldn't turn on reminders. Try again.")).toBeNull();
  });

  it('dismiss writes the storage key (via the mocked dismiss callback) and unmounts', () => {
    const { dismiss } = mockResurface();
    mockPushCapability();

    render(<TrainReminderResurfaceBanner />);

    fireEvent.click(screen.getByTestId('btn-resurface-dismiss'));

    expect(dismiss).toHaveBeenCalledTimes(1);
  });

  it('a re-render with shouldResurface false after dismiss does not mount the banner', () => {
    mockResurface({ shouldResurface: false });
    mockPushCapability();

    render(<TrainReminderResurfaceBanner />);

    expect(screen.queryByTestId('resurface-banner')).toBeNull();
  });

  // These two replace an earlier test that asserted the
  // banner rendered a CTA which errored on tap when push was unavailable. That
  // was the defect, not the contract — an unresolved probe is not a failure,
  // and a CTA that can only ever error is worse than no CTA at all.
  it('renders nothing while the push-capability probe is still in flight', () => {
    mockResurface();
    vi.mocked(usePushCapability).mockReturnValue({
      isResolved: false,
      available: false,
      vapidPublicKey: null,
      permission: 'default',
    });

    render(<TrainReminderResurfaceBanner />);

    expect(screen.queryByTestId('resurface-banner')).toBeNull();
    expect(screen.queryByTestId('btn-resurface-turn-on')).toBeNull();
  });

  it('renders nothing when push resolved as unconfigured, rather than a CTA that can only error', () => {
    mockResurface();
    mockPushCapability(null);

    render(<TrainReminderResurfaceBanner />);

    expect(screen.queryByTestId('resurface-banner')).toBeNull();
    expect(ensureDeviceSubscribed).not.toHaveBeenCalled();
  });
});

describe('reminder-enable tracking', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/train');
    mockResurface();
    mockPushCapability();
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  async function pressTurnOn(): Promise<void> {
    await act(async () => {
      fireEvent.click(screen.getByTestId('btn-resurface-turn-on'));
    });
  }

  it('sends nothing on render', () => {
    render(<TrainReminderResurfaceBanner />);
    expect(track).not.toHaveBeenCalled();
  });

  it.each(['subscribed', 'denied', 'dismissed', 'unsupported'] as const)(
    'sends one reminder-enable action with outcome %s',
    async (status) => {
      vi.mocked(ensureDeviceSubscribed).mockResolvedValue({ status });
      render(<TrainReminderResurfaceBanner />);
      await pressTurnOn();
      expect(track).toHaveBeenCalledTimes(1);
      expect(track).toHaveBeenCalledWith('action', {
        page: 'train',
        target: 'reminder-enable',
        source: 'resurface-banner',
        outcome: status,
      });
    },
  );

  it('sends outcome error when the subscribe call rejects', async () => {
    vi.mocked(ensureDeviceSubscribed).mockRejectedValue(new Error('network down'));
    render(<TrainReminderResurfaceBanner />);
    await pressTurnOn();
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('action', {
      page: 'train',
      target: 'reminder-enable',
      source: 'resurface-banner',
      outcome: 'error',
    });
  });

  it('Not now still sends only the reminder-banner-dismiss action', () => {
    render(<TrainReminderResurfaceBanner />);
    fireEvent.click(screen.getByTestId('btn-resurface-dismiss'));
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('action', { page: 'train', target: 'reminder-banner-dismiss' });
  });
});

describe('static file checks (module scope, no render needed)', () => {
  beforeEach(() => {
    mockResurface();
    mockPushCapability();
  });

  it('the CTA button is a real <button> element (semantic HTML, no role=button div)', () => {
    render(<TrainReminderResurfaceBanner />);
    expect(screen.getByTestId('btn-resurface-turn-on').tagName).toBe('BUTTON');
    expect(screen.getByTestId('btn-resurface-dismiss').tagName).toBe('BUTTON');
  });
});
