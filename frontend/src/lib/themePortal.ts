/**
 * A theme picked in the settings makes an entrance (View Transitions API; the looks are the
 * `data-portal` rules in index.css): Exile opens as a ragged portal out of the tapped button, the
 * Steampunk Library as the blades of an iris, Chess Clock sweeps in like a hand, frost creeps over the
 * screen from its edges, the Zen Garden is painted in broad strokes, FlawChess Valley bursts out
 * of the button like a comic's POW, and Classic switches its lamp on.
 * Browsers without the API, and prefers-reduced-motion, switch at once.
 */

import valleyUrl from '@/assets/themes/flawchess-valley/valley.webp';
import hallUrl from '@/assets/themes/chess-clock/hall.webp';
import nightBoardUrl from '@/assets/themes/classic/night-board.webp';
import naveUrl from '@/assets/themes/exile/nave.webp';
import lakeUrl from '@/assets/themes/frozen-lake/lake.webp';
import longRoomUrl from '@/assets/themes/old-library/long-room.webp';
import gardenUrl from '@/assets/themes/zen-garden/garden.webp';
import { themeChangeCount, type ThemeId } from '@/lib/appTheme';
import { prefersReducedMotion } from '@/lib/confetti';

/** The picture behind the page, which has to be there before the new theme comes in. */
const PAGE_ART: Record<ThemeId, string> = {
  classic: nightBoardUrl,
  'chess-clock': hallUrl,
  exile: naveUrl,
  'old-library': longRoomUrl,
  'frozen-lake': lakeUrl,
  'zen-garden': gardenUrl,
  'flawchess-valley': valleyUrl,
};

/** How long to wait for the picture before the theme comes in without it. */
const ART_WAIT_MS = 900;

/** Classic shows its picture from this width up only (index.css). */
const CLASSIC_ART_QUERY = '(min-width: 1024px)';

async function pageArtReady(id: ThemeId): Promise<void> {
  if (id === 'classic' && !window.matchMedia(CLASSIC_ART_QUERY).matches) return;
  const image = new Image();
  image.src = PAGE_ART[id];
  const timeout = new Promise<void>((resolve) => setTimeout(resolve, ART_WAIT_MS));
  await Promise.race([image.decode().catch(() => undefined), timeout]);
}

/** Runs `apply` (which must change the theme to `id` synchronously) behind that theme's entrance. */
export async function openThemePortal(id: ThemeId, origin: DOMRect | undefined, apply: () => void): Promise<void> {
  if (typeof document.startViewTransition !== 'function' || prefersReducedMotion()) {
    apply();
    return;
  }
  const changesBefore = themeChangeCount();
  await pageArtReady(id);
  // Another theme, Reset or a second tap got in while the art loaded: the latest choice stands.
  // Without this check the portal opened late and put its theme over it.
  if (themeChangeCount() !== changesBefore) return;
  const root = document.documentElement;
  const x = origin ? origin.left + origin.width / 2 : window.innerWidth / 2;
  const y = origin ? origin.top + origin.height / 2 : window.innerHeight / 2;
  root.style.setProperty('--portal-x', `${x}px`);
  root.style.setProperty('--portal-y', `${y}px`);
  root.dataset.portal = id;
  try {
    await document.startViewTransition(apply).finished;
  } finally {
    delete root.dataset.portal;
  }
}
