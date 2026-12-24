// @vitest-environment jsdom
/**
 * PersonaEloDisclosurePopover.test.tsx.
 *
 * Covers BOTH calibration states of the ELO disclosure by mocking
 * `PERSONA_CALIBRATION_MEASURED` (false by default, true per test). The
 * shipped (measured) state is also asserted through the real surface in
 * PersonaDetailSurface.test.tsx; here the provisional copy and the measured
 * copy with its lower-limit line are each pinned independently of the
 * generated value.
 */
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';

import { PersonaEloDisclosurePopover } from '../PersonaEloDisclosurePopover';

const measured = vi.hoisted(() => ({ value: false }));

vi.mock('@/generated/personaCalibration', async (importOriginal) => {
  const actual = await importOriginal<typeof import('@/generated/personaCalibration')>();
  return {
    ...actual,
    get PERSONA_CALIBRATION_MEASURED() {
      return measured.value;
    },
  };
});

afterEach(() => {
  cleanup();
  measured.value = false;
});

/** Hovers the trigger and waits for the popover body to open. */
async function openDisclosure() {
  vi.useFakeTimers();
  try {
    fireEvent.mouseEnter(screen.getByTestId('persona-elo-disclosure'));
    act(() => {
      vi.advanceTimersByTime(200);
    });
  } finally {
    vi.useRealTimers();
  }
  return waitFor(() => screen.getByTestId('persona-elo-disclosure-content'));
}

function renderPopover(isLowerLimit: boolean) {
  render(<PersonaEloDisclosurePopover isLowerLimit={isLowerLimit} ariaLabel="About this ELO" />);
}

describe('PersonaEloDisclosurePopover — provisional calibration', () => {
  it('says the ELO is provisional and never claims a measurement', async () => {
    renderPopover(false);

    const content = await openDisclosure();
    expect(content.textContent).toContain('provisional');
    expect(content.textContent).not.toContain('games against engines');
  });

  it('omits the lower-limit line', async () => {
    renderPopover(true);

    const content = await openDisclosure();
    expect(content.textContent).not.toContain('lower limit');
  });
});

describe('PersonaEloDisclosurePopover — popover-open tracking', () => {
  let track: ReturnType<typeof vi.fn>;

  beforeEach(() => {
    track = vi.fn();
    window.umami = { track, identify: vi.fn() };
    window.history.pushState({}, '', '/bots');
  });

  afterEach(() => {
    delete window.umami;
    window.history.pushState({}, '', '/');
  });

  it('sends nothing on render and one popover-open on first open', async () => {
    renderPopover(false);
    expect(track).not.toHaveBeenCalled();

    await openDisclosure();
    expect(track).toHaveBeenCalledTimes(1);
    expect(track).toHaveBeenCalledWith('popover-open', { page: 'bots', target: 'persona-elo-disclosure' });
  });
});

describe('PersonaEloDisclosurePopover — measured calibration', () => {
  it('claims the measurement once the calibration is real', async () => {
    measured.value = true;
    renderPopover(false);

    const content = await openDisclosure();
    // The bottom row met other bots only, no engine is weak enough for it.
    expect(content.textContent).toContain('games against engines or other bots');
    expect(content.textContent).toContain('Lichess scale');
    expect(content.textContent).not.toContain('provisional');
  });

  it('explains a label that is a lower limit, and only that one', async () => {
    measured.value = true;
    renderPopover(true);
    expect((await openDisclosure()).textContent).toContain('lower limit');

    cleanup();
    renderPopover(false);
    expect((await openDisclosure()).textContent).not.toContain('lower limit');
  });
});
