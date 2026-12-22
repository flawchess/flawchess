import type { ReactElement } from 'react';

/**
 * A number on a side's readout (clock badge, accuracy pill). The Chess Clock theme sets it in
 * seven-segment digits over the unlit segments of every digit, like a real LCD (`.lcd-digits` in
 * index.css). The other themes show plain text.
 */
export function LcdDigits({ children }: { children: string }): ReactElement {
  return (
    <span className="lcd-digits" data-unlit={children.replace(/\d/g, '8')}>
      {children}
    </span>
  );
}
