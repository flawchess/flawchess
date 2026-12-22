// @vitest-environment jsdom
/**
 * instrument.beforeSend.test.ts — FLAWCHESS-24: sentryBeforeSend must drop
 * unactionable axios XHR network-error noise (our own hard navigations
 * aborting in-flight requests, iOS Safari backgrounding) while still
 * reporting + fingerprinting the one variant that could evidence a real
 * Caddy/host outage: a foreground, online ERR_NETWORK. 401/500/ECONNABORTED
 * behavior must stay byte-identical to before this change.
 *
 * `isUnloading` is module-level state, so every test loads a fresh copy of
 * the module via `vi.resetModules()` + dynamic import — otherwise the
 * unloading case would poison every later test in this file.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

vi.mock('@sentry/react', () => ({
  init: vi.fn(),
  browserTracingIntegration: vi.fn(),
}));

interface AxiosLikeErrorInput {
  isAxiosError: true;
  code?: string;
  message?: string;
  response?: { status: number; data?: unknown };
  config?: { url?: string; method?: string };
}

function makeHint(error: AxiosLikeErrorInput): { originalException: unknown } {
  return { originalException: error };
}

function makeEvent(): Record<string, unknown> {
  return {};
}

const originalOnLine = navigator.onLine;
const originalVisibilityState = document.visibilityState;

beforeEach(() => {
  vi.resetModules();
  Object.defineProperty(navigator, 'onLine', { configurable: true, value: true });
  Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
});

afterEach(() => {
  Object.defineProperty(navigator, 'onLine', { configurable: true, value: originalOnLine });
  Object.defineProperty(document, 'visibilityState', {
    configurable: true,
    value: originalVisibilityState,
  });
});

describe('sentryBeforeSend (FLAWCHESS-24)', () => {
  it('drops ERR_NETWORK while the page is unloading (pagehide fired)', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    window.dispatchEvent(new Event('pagehide'));

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_NETWORK' }) as never,
    );
    expect(result).toBeNull();
  });

  it('drops ERR_NETWORK when navigator.onLine is false', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    Object.defineProperty(navigator, 'onLine', { configurable: true, value: false });

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_NETWORK' }) as never,
    );
    expect(result).toBeNull();
  });

  it('drops ERR_NETWORK when document.visibilityState is hidden', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_NETWORK' }) as never,
    );
    expect(result).toBeNull();
  });

  it('drops ERR_CANCELED under each of the three suppressible conditions', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    Object.defineProperty(navigator, 'onLine', { configurable: true, value: false });
    expect(
      sentryBeforeSend(
        makeEvent() as never,
        makeHint({ isAxiosError: true, code: 'ERR_CANCELED' }) as never,
      ),
    ).toBeNull();

    Object.defineProperty(navigator, 'onLine', { configurable: true, value: true });
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    expect(
      sentryBeforeSend(
        makeEvent() as never,
        makeHint({ isAxiosError: true, code: 'ERR_CANCELED' }) as never,
      ),
    ).toBeNull();

    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'visible' });
    window.dispatchEvent(new Event('pagehide'));
    expect(
      sentryBeforeSend(
        makeEvent() as never,
        makeHint({ isAxiosError: true, code: 'ERR_CANCELED' }) as never,
      ),
    ).toBeNull();
  });

  it('keeps and fingerprints ERR_NETWORK while foreground, online, and not unloading', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_NETWORK' }) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual([
      'api-network-error',
    ]);
  });

  it('keeps ERR_CANCELED while foreground and online, with no fingerprint added', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_CANCELED' }) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint?: string[] }).fingerprint).toBeUndefined();
  });

  it('drops a 401 response regardless of code (unchanged)', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 401 } }) as never,
    );
    expect(result).toBeNull();
  });

  it('fingerprints a 500 response as api-server-error (unchanged)', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 500 } }) as never,
    );
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual([
      'api-server-error',
    ]);
  });

  it('fingerprints a 502 response as api-http-502, not the default axios-stack group', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 502 } }) as never,
    );
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual(['api-http-502']);
  });

  it('gives 403 and 502 DIFFERENT fingerprints so they cannot share one issue', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const forbidden = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 403 } }) as never,
    );
    const badGateway = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 502 } }) as never,
    );

    const forbiddenPrint = (forbidden as unknown as { fingerprint: string[] }).fingerprint;
    const badGatewayPrint = (badGateway as unknown as { fingerprint: string[] }).fingerprint;
    expect(forbiddenPrint).toEqual(['api-http-403']);
    expect(badGatewayPrint).toEqual(['api-http-502']);
    expect(forbiddenPrint).not.toEqual(badGatewayPrint);
  });

  it('fingerprints a 422 response as api-http-422', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, response: { status: 422 } }) as never,
    );
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual(['api-http-422']);
  });

  it('fingerprints a timeout ECONNABORTED as api-timeout even while hidden/offline — a real attempted request', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    Object.defineProperty(navigator, 'onLine', { configurable: true, value: false });
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
    window.dispatchEvent(new Event('pagehide'));

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        code: 'ECONNABORTED',
        message: 'timeout of 30000ms exceeded',
      }) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual(['api-timeout']);
  });

  it('drops a browser-aborted request (FLAWCHESS-31) even while foreground and online', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        code: 'ECONNABORTED',
        message: 'Request aborted',
        config: { url: '/users/me/profile', method: 'get' },
      }) as never,
    );
    expect(result).toBeNull();
  });

  it('returns a non-axios error untouched', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    const plainEvent = makeEvent();

    const result = sentryBeforeSend(
      plainEvent as never,
      { originalException: new Error('boom') } as never,
    );
    expect(result).toBe(plainEvent);
    expect((result as unknown as { request?: unknown }).request).toBeUndefined();
  });
});

describe('sentryBeforeSend pasted-PGN rejection (FLAWCHESS-9W)', () => {
  /** The real prod failure: POST /imports/paste rejecting text that is not a game. */
  function pasteRejection(detail: unknown): AxiosLikeErrorInput {
    return {
      isAxiosError: true,
      response: { status: 422, data: { detail } },
      config: { url: '/imports/paste', method: 'post' },
    };
  }

  it('drops the 422 from POST /imports/paste when detail is the server string', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint(pasteRejection('Could not read that PGN as a complete game')) as never,
    );
    expect(result).toBeNull();
  });

  it('KEEPS a Pydantic schema 422 on the same endpoint — an array detail means we built a bad request', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint(pasteRejection([{ loc: ['body', 'user_color'], msg: 'unexpected value' }])) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual(['api-http-422']);
  });

  it('KEEPS a 422 from another endpoint — from_date > to_date is a frontend bug', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        response: { status: 422, data: { detail: 'from_date must be <= to_date' } },
        config: { url: '/library/games', method: 'get' },
      }) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual(['api-http-422']);
  });

  it('KEEPS a non-422 failure of the paste endpoint (a 500 is still a bug)', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        response: { status: 500, data: { detail: 'Internal Server Error' } },
        config: { url: '/imports/paste', method: 'post' },
      }) as never,
    );
    expect(event).not.toBeNull();
    expect((event as unknown as { fingerprint: string[] }).fingerprint).toEqual([
      'api-server-error',
    ]);
  });
});

describe('sentryBeforeSend headless guest refusal (FLAWCHESS-EG)', () => {
  function guestCreateFailure(status: number, detail: unknown): AxiosLikeErrorInput {
    return {
      isAxiosError: true,
      response: { status, data: { detail } },
      config: { url: '/auth/guest/create', method: 'post' },
    };
  }

  it('drops the 403 that refuses a guest account to a headless browser', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint(guestCreateFailure(403, 'HEADLESS_BROWSER_NOT_ALLOWED')) as never,
    );
    expect(result).toBeNull();
  });

  it('KEEPS any other 403 and the rate-limit 429 on the same endpoint', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const forbidden = sentryBeforeSend(
      makeEvent() as never,
      makeHint(guestCreateFailure(403, 'blocked by proxy')) as never,
    );
    const rateLimited = sentryBeforeSend(
      makeEvent() as never,
      makeHint(guestCreateFailure(429, 'Too many guest accounts created from this IP')) as never,
    );
    expect(forbidden).not.toBeNull();
    expect(rateLimited).not.toBeNull();
  });
});

describe('sentryBeforeSend request attachment (FLAWCHESS-64)', () => {
  it("attaches config.url and the uppercased config.method to event.request", async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        config: { url: '/auth/guest', method: 'post' },
      }) as never,
    );
    expect((event as unknown as { request: { url: string; method: string } }).request).toEqual({
      url: '/auth/guest',
      method: 'POST',
    });
  });

  it('leaves event.request undefined when the axios error carries no config', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      makeEvent() as never,
      makeHint({ isAxiosError: true, code: 'ERR_NETWORK' }) as never,
    );
    expect((event as unknown as { request?: unknown }).request).toBeUndefined();
  });

  it('still drops a 401 that also carries a config — the drop wins', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const result = sentryBeforeSend(
      makeEvent() as never,
      makeHint({
        isAxiosError: true,
        response: { status: 401 },
        config: { url: '/auth/me', method: 'get' },
      }) as never,
    );
    expect(result).toBeNull();
  });
});

describe('sentryBeforeSend page-URL query scrub', () => {
  // Sentry's HttpContext copies location.href into event.request.url and that
  // URL is not gated by dataCollection, so /reset-password?token=<JWT> would
  // leak the live reset token. sentryBeforeSend must scrub the query string.
  const RESET_URL = 'https://flawchess.com/reset-password?token=eyJhbGciOi.secret.jwt';

  it('scrubs the query string from event.request.url on a non-axios event', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      { request: { url: RESET_URL } } as never,
      { originalException: new Error('boom') } as never,
    );
    expect((event as unknown as { request: { url: string } }).request.url).toBe(
      'https://flawchess.com/reset-password?[Filtered]',
    );
  });

  it('scrubs the query string on an axios event that is kept', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      { request: { url: RESET_URL } } as never,
      makeHint({ isAxiosError: true, response: { status: 500 } }) as never,
    );
    expect((event as unknown as { request: { url: string } }).request.url).toBe(
      'https://flawchess.com/reset-password?[Filtered]',
    );
  });

  it('leaves a URL without a query string untouched', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      { request: { url: 'https://flawchess.com/openings' } } as never,
      { originalException: new Error('boom') } as never,
    );
    expect((event as unknown as { request: { url: string } }).request.url).toBe(
      'https://flawchess.com/openings',
    );
  });

  it('scrubs the query string from navigation breadcrumb from/to', async () => {
    const { sentryBeforeSend } = await import('@/instrument');

    const event = sentryBeforeSend(
      {
        breadcrumbs: [
          {
            category: 'navigation',
            data: { from: '/reset-password?token=eyJhbGciOi.secret.jwt', to: '/login?next=/train' },
          },
          { category: 'fetch', data: { url: '/api/openings/positions?color=white' } },
        ],
      } as never,
      { originalException: new Error('boom') } as never,
    );
    const breadcrumbs = (event as unknown as { breadcrumbs: { data: Record<string, string> }[] })
      .breadcrumbs;
    expect(breadcrumbs[0]?.data).toEqual({
      from: '/reset-password?[Filtered]',
      to: '/login?[Filtered]',
    });
    // fetch breadcrumbs stay as-is: dataCollection.urlQueryParams already gates them.
    expect(breadcrumbs[1]?.data.url).toBe('/api/openings/positions?color=white');
  });
});

describe('Sentry.init config', () => {
  it('ignoreErrors matches the real prod ServiceWorker-update-failure string', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    const prodMessage =
      "Failed to update a ServiceWorker for scope ('https://flawchess.com/'), script ('https://flawchess.com/sw.js')";
    expect(ignoreErrors.some((p) => p.test(prodMessage))).toBe(true);
  });

  it("ignoreErrors matches WebKit's wording for the same failure (FLAWCHESS-8P)", async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    const prodMessage = 'Script https://flawchess.com/sw.js load failed';
    expect(ignoreErrors.some((p) => p.test(prodMessage))).toBe(true);
  });

  it('ignoreErrors does NOT swallow an unrelated script load failure', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    const unrelated = 'Script https://flawchess.com/assets/index-abc123.js load failed';
    expect(ignoreErrors.some((p) => p.test(unrelated))).toBe(false);
  });

  it.each([
    "AbortError: Failed to register a ServiceWorker for scope ('https://flawchess.com/') with script ('https://flawchess.com/sw.js'): Operation has been aborted",
    "AbortError: Failed to register a ServiceWorker for scope ('https://flawchess.com/') with script ('https://flawchess.com/sw.js'): An unknown error occurred when fetching the script.",
  ])('ignoreErrors matches a network-lost ServiceWorker registration (FLAWCHESS-AQ, FLAWCHESS-DS): %s', async (prodMessage) => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    expect(ignoreErrors.some((p) => p.test(prodMessage))).toBe(true);
  });

  it('ignoreErrors does NOT swallow a ServiceWorker registration broken by a deploy', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    const brokenDeploy = [
      "SecurityError: Failed to register a ServiceWorker for scope ('https://flawchess.com/') with script ('https://flawchess.com/sw.js'): The script has an unsupported MIME type ('text/html').",
      "TypeError: Failed to register a ServiceWorker for scope ('https://flawchess.com/') with script ('https://flawchess.com/sw.js'): ServiceWorker script evaluation failed",
    ];
    for (const message of brokenDeploy) {
      expect(ignoreErrors.some((p) => p.test(message))).toBe(false);
    }
  });

  it('ignoreErrors matches a browser-extension runtime.sendMessage rejection (FLAWCHESS-DH)', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const ignoreErrors = (initCall?.ignoreErrors ?? []) as RegExp[];
    const prodMessage = 'Invalid call to runtime.sendMessage(). Tab not found.';
    expect(ignoreErrors.some((p) => p.test(prodMessage))).toBe(true);
  });

  it('denyUrls matches a Cloudflare beacon.min.js frame URL', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const denyUrls = (initCall?.denyUrls ?? []) as RegExp[];
    const beaconUrl = 'https://static.cloudflareinsights.com/beacon.min.js/xyz';
    expect(denyUrls.some((p) => p.test(beaconUrl))).toBe(true);
  });

  it('denyUrls matches Startpage proxy frames but not our own (FLAWCHESS-E7)', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0];
    const denyUrls = (initCall?.denyUrls ?? []) as RegExp[];
    const isDenied = (url: string) => denyUrls.some((p) => p.test(url));
    expect(isDenied('https://av-eu1.startpage.com/__av/AWsqksOM3-8rfM_5an0Makfg28Bz')).toBe(true);
    expect(isDenied('https://flawchess.com/assets/PlayerBar-0OKN2wU0.js')).toBe(false);
  });

  // Sentry v11 flipped the dataCollection defaults to collect
  // everything (IP, cookies, bodies, headers) and attachStacktrace to true. This
  // pins the v10 behavior so an accidental removal fails here, not silently in prod.
  it('keeps the v10 privacy baseline under Sentry v11 (dataCollection + attachStacktrace)', async () => {
    const Sentry = await import('@sentry/react');
    await import('@/instrument');

    const initCall = vi.mocked(Sentry.init).mock.calls[0]?.[0] as Record<string, unknown> | undefined;
    const dataCollection = initCall?.dataCollection as
      | {
          userInfo?: unknown;
          cookies?: unknown;
          httpBodies?: unknown;
          httpHeaders?: { request?: unknown; response?: unknown };
          urlQueryParams?: unknown;
        }
      | undefined;

    expect(dataCollection?.userInfo).toBe(false);
    expect(dataCollection?.cookies).toBe(false);
    expect(dataCollection?.httpBodies).toEqual([]);

    // Header and query-param collection stays deny-listed (never the boolean true).
    const denyShape = { deny: expect.arrayContaining(['-ip', '-user']) };
    expect(dataCollection?.httpHeaders?.request).toEqual(expect.objectContaining(denyShape));
    expect(dataCollection?.httpHeaders?.response).toEqual(expect.objectContaining(denyShape));
    expect(dataCollection?.urlQueryParams).toEqual(
      expect.objectContaining({ deny: expect.arrayContaining(['-ip']) }),
    );

    expect(initCall?.attachStacktrace).toBe(false);
  });
});

describe('sentryBeforeSend (FLAWCHESS-C6)', () => {
  const originalLocation = window.location;

  afterEach(() => {
    Object.defineProperty(window, 'location', { configurable: true, value: originalLocation });
    window.sessionStorage.clear();
  });

  it('keeps a plain error event when no stale-chunk reload is pending', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    const event = makeEvent();

    expect(sentryBeforeSend(event as never, { originalException: new TypeError('x') } as never)).toBe(
      event,
    );
  });

  it('drops every event once a stale-chunk recovery reload has been triggered', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    const { handleVitePreloadError } = await import('@/lib/stalePreloadReload');
    window.sessionStorage.clear();
    Object.defineProperty(window, 'location', { configurable: true, value: { reload: vi.fn() } });

    handleVitePreloadError(new Event('vite:preloadError', { cancelable: true }));

    const lazyError = new TypeError("undefined is not an object (evaluating 'e._result.default')");
    expect(sentryBeforeSend(makeEvent() as never, { originalException: lazyError } as never)).toBeNull();
  });
});

describe('stale-build diagnostic event (quick 261107-dnz)', () => {
  it('is kept by sentryBeforeSend', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    const { STALE_BUILD_SENTRY_MESSAGE } = await import('@/lib/staleBuildDiagnostics');
    const event = { message: STALE_BUILD_SENTRY_MESSAGE, level: 'info' };

    expect(sentryBeforeSend(event as never, {} as never)).toBe(event);
  });

  it('matches none of the ignoreErrors patterns passed to Sentry.init', async () => {
    await import('@/instrument');
    const Sentry = await import('@sentry/react');
    const { STALE_BUILD_SENTRY_MESSAGE } = await import('@/lib/staleBuildDiagnostics');
    const options = vi.mocked(Sentry.init).mock.calls[0][0] as { ignoreErrors: Array<string | RegExp> };

    expect(options.ignoreErrors.length).toBeGreaterThan(0);
    for (const pattern of options.ignoreErrors) {
      const matches = typeof pattern === 'string'
        ? STALE_BUILD_SENTRY_MESSAGE.includes(pattern)
        : pattern.test(STALE_BUILD_SENTRY_MESSAGE);
      expect(matches).toBe(false);
    }
  });
});

describe('sentryBeforeSend hidden-tab engine failures (FLAWCHESS-C2/C3/C4)', () => {
  const ENGINE_MESSAGES = [
    'Stockfish engine worker: worker load failure',
    'Stockfish grading worker: worker load failure',
    'Stockfish worker pool: worker load failure',
    'Maia worker: worker load failure',
    'FlawChess engine: a provider failed to become ready',
  ];

  function hide(): void {
    Object.defineProperty(document, 'visibilityState', { configurable: true, value: 'hidden' });
  }

  it.each(ENGINE_MESSAGES)('drops "%s" while the tab is hidden', async (message) => {
    const { sentryBeforeSend } = await import('@/instrument');
    hide();

    expect(
      sentryBeforeSend(makeEvent() as never, { originalException: new Error(message) } as never),
    ).toBeNull();
  });

  it.each(ENGINE_MESSAGES)('keeps "%s" while the tab is visible', async (message) => {
    const { sentryBeforeSend } = await import('@/instrument');
    const event = makeEvent();

    expect(sentryBeforeSend(event as never, { originalException: new Error(message) } as never)).toBe(
      event,
    );
  });

  it('keeps an unrelated error while the tab is hidden', async () => {
    const { sentryBeforeSend } = await import('@/instrument');
    hide();
    const event = makeEvent();

    expect(
      sentryBeforeSend(event as never, {
        originalException: new Error('Maia worker: page was killed while Maia was active'),
      } as never),
    ).toBe(event);
  });
});
