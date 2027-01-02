// @vitest-environment jsdom
/**
 * PersonaDetailSurface.test.tsx.
 *
 * @sentry/react is mocked (its ESM module namespace is not configurable) —
 * `botPersonaSetupSettings.ts` calls `Sentry.captureException` on corrupt
 * localStorage, which none of these tests exercise, but the import must
 * resolve. jsdom supplies a real `localStorage`.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

import { PersonaDetailSurface } from '../PersonaDetailSurface';
import { PERSONA_REGISTRY } from '@/lib/personas/personaRegistry';
import { PERSONA_CALIBRATION_MEASURED } from '@/generated/personaCalibration';
import { BOT_STYLE_BUNDLES } from '@/lib/engine/botStyleBundles';
import {
  writePersonaSetupSettings,
  BOT_PERSONA_SETUP_SETTINGS_KEY_PREFIX,
} from '@/lib/personas/botPersonaSetupSettings';
import type { BotGameSettings } from '@/hooks/useBotGame';
import { setTheme } from '@/lib/appTheme';

vi.mock('@sentry/react', () => ({ captureException: vi.fn() }));

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  cleanup();
});

const PERSONA = PERSONA_REGISTRY['grinder-1200'];
const OWNER_KEY = 'user@example.com';

function renderSurface(
  overrides: Partial<Parameters<typeof PersonaDetailSurface>[0]> = {},
) {
  const onOpenChange = vi.fn();
  const onStart = vi.fn();
  render(
    <PersonaDetailSurface
      persona={PERSONA}
      ownerKey={OWNER_KEY}
      open={true}
      onOpenChange={onOpenChange}
      onStart={onStart}
      {...overrides}
    />,
  );
  return { onOpenChange, onStart };
}

describe('PersonaDetailSurface — rendering', () => {
  it('shows the bio, color chips, TC chips, and a single Play button', () => {
    renderSurface();

    expect(screen.getByTestId('persona-detail-bio').textContent).toBe(PERSONA.bio);
    expect(screen.getByTestId('persona-color-white')).toBeTruthy();
    expect(screen.getByTestId('persona-color-black')).toBeTruthy();
    expect(screen.getByTestId('persona-color-random')).toBeTruthy();
    expect(screen.getByTestId('persona-tc-10-0')).toBeTruthy();
    expect(screen.getByTestId('btn-persona-play')).toBeTruthy();
  });

  it('marks the strongest bots as corrupted, and only in the Exile theme', () => {
    const strongest = PERSONA_REGISTRY['grinder-1800'];
    renderSurface({ persona: strongest });
    expect(screen.queryByTestId('persona-detail-corrupted')).toBeNull();

    act(() => setTheme('exile'));
    expect(screen.getByTestId('persona-detail-corrupted')).toBeTruthy();
    cleanup();
    renderSurface();
    expect(screen.queryByTestId('persona-detail-corrupted')).toBeNull();
    act(() => setTheme('classic'));
  });

  it('renders no ELO/strength picker — display-only calibrated ELO + style text only', () => {
    renderSurface();

    expect(screen.getByTestId('persona-detail-meta').textContent).toBe(
      `${PERSONA.style} · ${PERSONA.calibratedLabel}`,
    );
    expect(screen.queryByTestId('setup-elo')).toBeNull();
    expect(screen.queryByRole('slider')).toBeNull();
  });

  it('mounts the ELO disclosure popover trigger for every persona', () => {
    renderSurface();

    expect(screen.getByTestId('persona-elo-disclosure')).toBeTruthy();
  });

  it('returns null (renders nothing) when persona is null', () => {
    const { container } = render(
      <PersonaDetailSurface
        persona={null}
        ownerKey={OWNER_KEY}
        open={true}
        onOpenChange={vi.fn()}
        onStart={vi.fn()}
      />,
    );
    expect(container.innerHTML).toBe('');
  });

  it('defaults color/TC to DEFAULT_PERSONA_SETUP_SETTINGS when nothing is persisted', () => {
    renderSurface();

    expect(screen.getByTestId('persona-color-random').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('persona-tc-10-0').getAttribute('aria-pressed')).toBe('true');
  });

  it('defaults color/TC to the persisted last-used values when present', () => {
    writePersonaSetupSettings(OWNER_KEY, { colorPreference: 'black', tcLabel: '5+3' });

    renderSurface();

    expect(screen.getByTestId('persona-color-black').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('persona-tc-5-3').getAttribute('aria-pressed')).toBe('true');
  });
});

describe('PersonaDetailSurface — Play builds the pinned BotGameSettings', () => {
  it('builds settings with the pinned botElo/blend/personaId, the by-reference style, and calls onStart exactly once', () => {
    const { onStart, onOpenChange } = renderSurface();

    fireEvent.click(screen.getByTestId('persona-color-white'));
    fireEvent.click(screen.getByTestId('persona-tc-5-3'));
    fireEvent.click(screen.getByTestId('btn-persona-play'));

    expect(onStart).toHaveBeenCalledTimes(1);
    const settings = onStart.mock.calls[0]?.[0] as BotGameSettings;
    expect(settings.botElo).toBe(PERSONA.botElo);
    expect(settings.blend).toBe(PERSONA.blend);
    expect(settings.personaId).toBe(PERSONA.id);
    // Reference identity, not a clone.
    expect(settings.style).toBe(BOT_STYLE_BUNDLES[PERSONA.style]);
    expect(settings.userColor).toBe('white');
    expect(settings.baseSeconds).toBe(300);
    expect(settings.incrementSeconds).toBe(3);
    expect(settings.samplingTemperature).toBeUndefined();
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it('passes the sampling temperature of a bottom-row bot', () => {
    const { onStart } = renderSurface({ persona: PERSONA_REGISTRY['wall-600'] });
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    expect((onStart.mock.calls[0]?.[0] as BotGameSettings).samplingTemperature).toBe(1.5);
  });

  it('resolves an unresolved Random color preference to a concrete color before Play fires', () => {
    const { onStart } = renderSurface();
    // Random is the default color preference — do not touch the color chips.
    fireEvent.click(screen.getByTestId('btn-persona-play'));

    const settings = onStart.mock.calls[0]?.[0] as BotGameSettings;
    expect(settings.userColor === 'white' || settings.userColor === 'black').toBe(true);
  });

  it('persists the chosen color/TC preference under the persona settings key on Play', () => {
    renderSurface();

    fireEvent.click(screen.getByTestId('persona-color-black'));
    fireEvent.click(screen.getByTestId('persona-tc-5-3'));
    fireEvent.click(screen.getByTestId('btn-persona-play'));

    const raw = localStorage.getItem(`${BOT_PERSONA_SETUP_SETTINGS_KEY_PREFIX}${OWNER_KEY}`);
    expect(raw).not.toBeNull();
    expect(JSON.parse(raw as string)).toEqual({
      colorPreference: 'black',
      tcLabel: '5+3',
      botMayResign: true,
    });
  });

  it('the bot may resign by default, and the switch is passed on and remembered', () => {
    const first = renderSurface();
    const resignSwitch = screen.getByTestId('switch-bot-may-resign');
    expect(resignSwitch.getAttribute('aria-checked')).toBe('true');
    fireEvent.click(resignSwitch);
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    expect((first.onStart.mock.calls[0]?.[0] as BotGameSettings).botMayResign).toBe(false);

    cleanup();
    const second = renderSurface();
    expect(screen.getByTestId('switch-bot-may-resign').getAttribute('aria-checked')).toBe('false');
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    expect((second.onStart.mock.calls[0]?.[0] as BotGameSettings).botMayResign).toBe(false);
  });

  it('settings saved before the switch existed read as on', () => {
    writePersonaSetupSettings(OWNER_KEY, { colorPreference: 'black', tcLabel: '5+3' });
    const { onStart } = renderSurface();
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    const settings = onStart.mock.calls[0]?.[0] as BotGameSettings;
    expect(settings.botMayResign).toBe(true);
    expect(settings.baseSeconds).toBe(300);
  });
});

describe('PersonaDetailSurface — ELO disclosure popover copy', () => {
  /** Hovers the ELO disclosure trigger and waits for the popover body to open. */
  async function openEloDisclosure() {
    vi.useFakeTimers();
    try {
      const trigger = screen.getByTestId('persona-elo-disclosure');
      fireEvent.mouseEnter(trigger);
      act(() => {
        vi.advanceTimersByTime(200);
      });
    } finally {
      vi.useRealTimers();
    }
    return waitFor(() => screen.getByTestId('persona-elo-disclosure-content'));
  }

  // PERSONA_CALIBRATION_MEASURED is true, so the real surface shows the
  // measured copy: the popover claims a measurement (never "provisional"), and
  // for a bot labelled "2400+" it says that this is a lower limit. These assert
  // that wiring through the real surface — the mocked both-states unit coverage
  // lives in PersonaEloDisclosurePopover.test.tsx.
  it('surfaces the measured claim now that the calibration is fitted', async () => {
    renderSurface(); // PERSONA = grinder-1200

    const content = await openEloDisclosure();
    expect(PERSONA_CALIBRATION_MEASURED).toBe(true);
    expect(content.textContent).toContain('games against engines');
    expect(content.textContent).not.toContain('provisional');
    expect(content.textContent).not.toContain('lower limit');
  });

  it('says that the rating of a top-rung persona is a lower limit', async () => {
    render(
      <PersonaDetailSurface
        persona={PERSONA_REGISTRY['grinder-1800']}
        ownerKey={OWNER_KEY}
        open={true}
        onOpenChange={vi.fn()}
        onStart={vi.fn()}
      />,
    );

    const content = await openEloDisclosure();
    expect(content.textContent).toContain('lower limit');
  });
});

describe('PersonaDetailSurface with a chosen start position (Phase 293)', () => {
  const START = {
    fen: 'r1bqkbnr/pppp1ppp/2n5/4p3/2B1P3/5N2/PPPP1PPP/RNBQK2R b KQkq - 3 3',
    userColor: 'black' as const,
  };
  const REMEMBERED = { colorPreference: 'white' as const, tcLabel: '5+3', botMayResign: true };

  it('preselects the color of the position, and the bot may not resign', () => {
    writePersonaSetupSettings(OWNER_KEY, REMEMBERED);
    const { onStart } = renderSurface({ startPosition: START });
    expect(screen.getByTestId('persona-color-black').getAttribute('aria-pressed')).toBe('true');
    expect(screen.getByTestId('switch-bot-may-resign').getAttribute('aria-checked')).toBe('false');
    expect(screen.getByTestId('persona-detail-color').textContent).toContain('Black to move');
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    expect(onStart.mock.calls[0]?.[0]).toMatchObject({ userColor: 'black', botMayResign: false });
  });

  it('remembers the time control only', () => {
    writePersonaSetupSettings(OWNER_KEY, REMEMBERED);
    renderSurface({ startPosition: START });
    fireEvent.click(screen.getByTestId('persona-tc-10-0'));
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    const saved: unknown = JSON.parse(
      localStorage.getItem(`${BOT_PERSONA_SETUP_SETTINGS_KEY_PREFIX}${OWNER_KEY}`) ?? 'null',
    );
    expect(saved).toEqual({ ...REMEMBERED, tcLabel: '10+0' });
  });

  it('lets the player change both', () => {
    const { onStart } = renderSurface({ startPosition: START });
    fireEvent.click(screen.getByTestId('persona-color-white'));
    fireEvent.click(screen.getByTestId('switch-bot-may-resign'));
    fireEvent.click(screen.getByTestId('btn-persona-play'));
    expect(onStart.mock.calls[0]?.[0]).toMatchObject({ userColor: 'white', botMayResign: true });
  });
});
