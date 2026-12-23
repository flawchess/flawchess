import type { ReactElement } from 'react';

/**
 * What lies behind a board's squares: the void and the torn parchment floor of the Exile theme, the
 * printed page of the Steampunk Library theme, the vinyl mat of the Chess Clock theme. All of it is CSS
 * (`.board-backdrop` in index.css), and Classic hides the element (its squares are solid), so a theme switch needs no render. Place it before the board inside a positioned box of the board's size.
 *
 * `mini` paints one flat picture instead of the moving layers: pages show up to 20 mini boards.
 */
export function BoardBackdrop({ mini = false }: { mini?: boolean }): ReactElement {
  return (
    <div aria-hidden="true" className={mini ? 'board-backdrop-mini' : 'board-backdrop'}>
      {!mini && <span className="board-backdrop-stars" />}
    </div>
  );
}
