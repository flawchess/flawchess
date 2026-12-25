import { useTheme, type ThemeId } from '@/lib/appTheme';

/** How a theme draws its board arrows (ThemedArrow.tsx). */
export type ArrowLook = 'beam' | 'lcd' | 'clock-hand' | 'ice' | 'brush' | 'comic';

/** `null`: the plain arrow, one `<path>` in the arrow's color. */
const LOOK_BY_THEME: Record<ThemeId, ArrowLook | null> = {
  classic: null,
  'chess-clock': 'lcd',
  exile: 'beam',
  'old-library': 'clock-hand',
  'frozen-lake': 'ice',
  'zen-garden': 'brush',
  'flawchess-valley': 'comic',
};

export function useArrowLook(): ArrowLook | null {
  return LOOK_BY_THEME[useTheme()];
}
