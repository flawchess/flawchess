/**
 * useTrainRulesPage: opens a mode's rules from its card on their own page, and closes them again
 * (Phase 282 D-35).
 *
 * The rules are a normal history entry, so the browser's (and Android's) Back closes them too.
 * The landing stays mounted but hidden meanwhile, so the card's open Settings footer is still
 * open on return. Its scroll position is not: the hidden landing makes the page short, so the
 * browser drops it. This hook keeps it and puts it back.
 */

import { useCallback, useLayoutEffect, useRef } from 'react';
import { useLocation, useNavigate } from 'react-router';
import { TRAIN_RULES_PATHS, TRAIN_TAB_PATHS } from '@/lib/trainRoute';
import type { RulesMode } from '@/lib/trainRules';

/** Navigation state of a rules entry that a card opened: Today is right behind it. */
const FROM_CARD_STATE = { rulesFromCard: true } as const;

function isFromCard(state: unknown): boolean {
  return typeof state === 'object' && state !== null && 'rulesFromCard' in state;
}

export interface TrainRulesPage {
  openRules: (mode: RulesMode) => void;
  /** Referentially stable while the location is: the bottom bar's payload carries it. */
  closeRules: () => void;
}

export function useTrainRulesPage(isToday: boolean): TrainRulesPage {
  const navigate = useNavigate();
  const { state } = useLocation();
  const fromCard = isFromCard(state);
  const landingScrollY = useRef<number | null>(null);

  const openRules = useCallback(
    (mode: RulesMode): void => {
      landingScrollY.current = window.scrollY;
      void navigate(TRAIN_RULES_PATHS[mode], { state: FROM_CARD_STATE });
    },
    [navigate],
  );
  const closeRules = useCallback((): void => {
    // Bug fix (Phase 282 review): this went back from every entry but the one the app was loaded
    // on. After a deep link through the sign-in page that left Train, or did nothing.
    if (fromCard) void navigate(-1);
    else void navigate(TRAIN_TAB_PATHS.today, { replace: true });
  }, [navigate, fromCard]);

  // Runs after every change of `isToday`: leaving Today the rules start at the top, coming back
  // the landing is where it was. Any other way back to Today (a nav link) restores it as well.
  useLayoutEffect(() => {
    if (landingScrollY.current === null) return;
    if (!isToday) {
      window.scrollTo({ top: 0 });
      return;
    }
    window.scrollTo({ top: landingScrollY.current });
    landingScrollY.current = null;
  }, [isToday]);

  return { openRules, closeRules };
}
