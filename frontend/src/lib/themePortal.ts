/**
 * The theme switch into Exile opens as a portal: the new theme grows out of the tapped button in
 * a ragged ring of light (View Transitions API; the look is `data-portal` in index.css). Browsers
 * without the API, and prefers-reduced-motion, switch at once.
 */

import cosmosUrl from '@/assets/themes/exile/cosmos.webp';
import { themeChangeCount } from '@/lib/appTheme';
import { prefersReducedMotion } from '@/lib/confetti';

/** How long to wait for the cosmos before opening onto a plain dark page instead. */
const COSMOS_WAIT_MS = 900;

async function cosmosReady(): Promise<void> {
  const image = new Image();
  image.src = cosmosUrl;
  const timeout = new Promise<void>((resolve) => setTimeout(resolve, COSMOS_WAIT_MS));
  await Promise.race([image.decode().catch(() => undefined), timeout]);
}

/** Runs `apply` (which must change the theme synchronously) behind a portal opening at `origin`. */
export async function openThemePortal(origin: DOMRect | undefined, apply: () => void): Promise<void> {
  if (typeof document.startViewTransition !== 'function' || prefersReducedMotion()) {
    apply();
    return;
  }
  const changesBefore = themeChangeCount();
  await cosmosReady();
  // Another theme, Reset or a second tap got in while the art loaded: the latest choice stands.
  // Without this check the portal opened late and put Exile over it.
  if (themeChangeCount() !== changesBefore) return;
  const root = document.documentElement;
  const x = origin ? origin.left + origin.width / 2 : window.innerWidth / 2;
  const y = origin ? origin.top + origin.height / 2 : window.innerHeight / 2;
  root.style.setProperty('--portal-x', `${x}px`);
  root.style.setProperty('--portal-y', `${y}px`);
  root.dataset.portal = '';
  try {
    await document.startViewTransition(apply).finished;
  } finally {
    delete root.dataset.portal;
  }
}
