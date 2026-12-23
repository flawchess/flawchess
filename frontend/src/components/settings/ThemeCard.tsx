import type { ReactElement } from 'react';
import { ThemesRouteStop } from '@/components/feature-route/ThemesRouteStop';
import { Card, CardBody, CardHeader } from '@/components/ui/card';
import { ToggleGroup, ToggleGroupItem } from '@/components/ui/toggle-group';
import { trackEvent } from '@/lib/analytics';
import { isThemeId, setTheme, THEME_IDS, useTheme, type ThemeId } from '@/lib/appTheme';
import type { SettingId } from '@/lib/engineSettings';
import { darkSquareStyle, lightSquareStyle } from '@/lib/theme';
import { openThemePortal } from '@/lib/themePortal';

const THEME_SETTING_ID: SettingId = 'theme';

const THEME_LABELS: Record<ThemeId, string> = {
  classic: 'Classic',
  'chess-clock': 'Chess Clock',
  exile: 'Pawn of Exile',
  'old-library': 'Steampunk Library',
  'frozen-lake': 'Frozen Lake',
  'zen-garden': 'Zen Garden',
};

function themeTestId(id: ThemeId): string {
  return `settings-theme-${id}`;
}

/**
 * A theme's page, board and button colors. `data-theme` on the wrapper resolves the CSS
 * variables to THAT theme, whichever one is active, so no color is repeated here.
 */
function ThemeSwatch({ id }: { id: ThemeId }): ReactElement {
  return (
    <span
      data-theme={id}
      aria-hidden="true"
      className="flex items-center gap-1.5 rounded-md border border-border bg-background p-1.5"
    >
      <span className="theme-swatch-board grid grid-cols-2 overflow-hidden rounded-sm">
        <span className="size-3" style={lightSquareStyle} />
        <span className="size-3" style={darkSquareStyle} />
        <span className="size-3" style={darkSquareStyle} />
        <span className="size-3" style={lightSquareStyle} />
      </span>
      <span className="h-3 w-7 rounded-sm bg-brand-brown" />
    </span>
  );
}

/** Color theme picker. Applies at once, kept on this device. */
export function ThemeCard(): ReactElement {
  const theme = useTheme();

  const handleChange = (next: string): void => {
    // Radix emits '' when the active item is re-tapped: keep the theme, send nothing.
    if (!isThemeId(next) || next === theme) return;
    const apply = (): void => {
      setTheme(next);
      trackEvent('settings-change', { setting: THEME_SETTING_ID, value: next });
    };
    if (next === 'exile') {
      const button = document.querySelector(`[data-testid="${themeTestId(next)}"]`);
      void openThemePortal(button?.getBoundingClientRect(), apply);
    } else {
      apply();
    }
  };

  return (
    <Card as="section" data-testid="settings-section-theme">
      <CardHeader as="h2" size="compact">
        <span className="relative pr-4">
          Theme
          <ThemesRouteStop />
        </span>
      </CardHeader>
      <CardBody>
        <ToggleGroup
          type="single"
          value={theme}
          onValueChange={handleChange}
          variant="outline"
          spacing={2}
          className="grid w-full grid-cols-2"
          aria-label="Theme"
          data-testid="settings-theme"
        >
          {THEME_IDS.map((id) => (
            <ToggleGroupItem
              key={id}
              value={id}
              data-testid={themeTestId(id)}
              className="h-auto min-h-11 flex-col gap-1.5 py-2 text-sm lg:flex-row lg:justify-start lg:gap-3"
            >
              <ThemeSwatch id={id} />
              {THEME_LABELS[id]}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </CardBody>
    </Card>
  );
}
