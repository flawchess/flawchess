// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest';
import {
  LAST_SECTION_STORAGE_KEY,
  lastSectionLandingPath,
  rememberLastSection,
} from '@/lib/lastSection';

afterEach(() => {
  vi.restoreAllMocks();
  localStorage.clear();
});

describe('lastSectionLandingPath', () => {
  it('defaults to the games library when nothing is stored', () => {
    expect(lastSectionLandingPath()).toBe('/library/games');
  });

  it.each([
    ['/library/import', '/library/games'],
    ['/library/stats', '/library/games'],
    ['/train', '/train'],
    ['/train/threat-check', '/train'],
    ['/bots', '/bots'],
    ['/openings/explorer', '/openings'],
    ['/endgames', '/endgames'],
  ])('after a visit to %s it lands on %s', (visited, landing) => {
    rememberLastSection(visited);
    expect(lastSectionLandingPath()).toBe(landing);
  });

  it.each(['/analysis', '/admin', '/activity', '/welcome', '/', '/trainer'])(
    'a visit to %s keeps the section used before it',
    (visited) => {
      rememberLastSection('/train');
      rememberLastSection(visited);
      expect(lastSectionLandingPath()).toBe('/train');
    },
  );

  it('stores the section key, never the path', () => {
    rememberLastSection('/train/blunder-check?foo=bar');
    expect(localStorage.getItem(LAST_SECTION_STORAGE_KEY)).toBe('train');
  });

  it.each(['/train', 'https://evil.com', 'constructor', 'toString', ''])(
    'ignores the stored value %j',
    (stored) => {
      localStorage.setItem(LAST_SECTION_STORAGE_KEY, stored);
      expect(lastSectionLandingPath()).toBe('/library/games');
    },
  );

  it('falls back to the default when storage throws', () => {
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('blocked');
    });
    expect(() => rememberLastSection('/train')).not.toThrow();
    expect(lastSectionLandingPath()).toBe('/library/games');
  });
});
