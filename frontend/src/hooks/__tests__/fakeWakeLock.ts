import { vi } from 'vitest';
import type { Mock } from 'vitest';

export interface FakeWakeLock {
  request: Mock;
  release: Mock;
  /** jsdom has no Wake Lock API: takes the fake away again. */
  uninstall: () => void;
}

/** A screen wake lock that is always granted, for tests of the screens that hold one. */
export function installFakeWakeLock(): FakeWakeLock {
  const release = vi.fn(() => Promise.resolve());
  const request = vi.fn(() => Promise.resolve({ release, addEventListener: vi.fn() }));
  Object.defineProperty(navigator, 'wakeLock', { value: { request }, configurable: true });
  return { request, release, uninstall: () => void Reflect.deleteProperty(navigator, 'wakeLock') };
}
