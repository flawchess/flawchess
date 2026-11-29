import type { ReactElement, ReactNode } from 'react';
import { Switch } from '@/components/ui/switch';

/**
 * Engine-card header: a Switch + accented label row, used by `AnalysisTabs.tsx`'s
 * `FlawChessCard`. The Stockfish strip lost its header in Phase 267 (the switch is
 * in Settings), and with it the last caller of the old `icon` prop.
 */
export function EngineToggleHeader({
  checked,
  onCheckedChange,
  accent,
  testId,
  ariaLabel,
  children,
}: {
  checked: boolean;
  onCheckedChange: (checked: boolean) => void;
  accent: string;
  testId: string;
  ariaLabel: string;
  children: ReactNode;
}): ReactElement {
  return (
    <>
      <Switch
        checked={checked}
        onCheckedChange={onCheckedChange}
        aria-label={ariaLabel}
        data-testid={testId}
        style={checked ? { backgroundColor: accent } : undefined}
      />
      {/* min-w-0 + truncate: on narrow phones (iPhone SE) the FlawChess label
          ("FlawChess, 1591 ELO, 400 Nodes") wrapped to two lines; ellipsize instead. */}
      <span className="flex min-w-0 items-center text-sm font-medium" style={{ color: accent }}>
        <span className="truncate">{children}</span>
      </span>
    </>
  );
}
